from typing import Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator
from sqlalchemy.orm import Session

from app.core.access import course_access, courses_query, tenant
from app.core.deps import get_current_user, require_roles
from app.database import get_db
from app.models.course import Course
from app.models.course_integration import CourseIntegration
from app.models.institution import InstitutionType
from app.models.training import TrainingBatch, TrainingBatchEnrollment
from app.models.user import User, UserRole

router = APIRouter(prefix="/course-integrations", tags=["course integrations"])


class IntegrationDetails(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    kind: Literal["meeting", "assignment", "quiz"]
    title: str = Field(min_length=1, max_length=160)
    url: HttpUrl

    @field_validator("url")
    @classmethod
    def secure_url(cls, value):
        if len(str(value)) > 2048:
            raise ValueError("The link must be 2048 characters or fewer")
        parts = urlsplit(str(value))
        if parts.scheme != "https" or parts.username is not None or parts.password is not None:
            raise ValueError("Enter an HTTPS link without credentials")
        return value


class IntegrationOut(IntegrationDetails):
    model_config = ConfigDict(from_attributes=True)
    id: int
    course_id: int


@router.get("/", response_model=list[IntegrationOut])
def list_integrations(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    allowed = courses_query(db, user).with_entities(Course.id)
    if user.role == UserRole.student and user.institution.institution_type == InstitutionType.training_institution.value:
        allowed = allowed.filter(Course.id.in_(db.query(TrainingBatch.course_id).join(
            TrainingBatchEnrollment, TrainingBatchEnrollment.batch_id == TrainingBatch.id,
        ).filter(TrainingBatch.institution_id == tenant(user), TrainingBatchEnrollment.student_id == user.id,
                 TrainingBatchEnrollment.status.in_(("active", "completed")))))
    return db.query(CourseIntegration).filter(CourseIntegration.course_id.in_(allowed)).order_by(
        CourseIntegration.id.desc(),
    ).all()


@router.post("/{course_id}", status_code=201, response_model=IntegrationOut)
def add_integration(course_id: int, details: IntegrationDetails, db: Session = Depends(get_db),
                    user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    course_access(db, user, course_id, manage=True)
    link = CourseIntegration(course_id=course_id, **details.model_dump(mode="json"))
    db.add(link)
    db.commit()
    db.refresh(link)
    return link


@router.patch("/{course_id}/{link_id}", response_model=IntegrationOut)
def edit_integration(course_id: int, link_id: int, details: IntegrationDetails, db: Session = Depends(get_db),
                     user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    course_access(db, user, course_id, manage=True)
    link = db.query(CourseIntegration).filter_by(id=link_id, course_id=course_id).first()
    if link is None:
        raise HTTPException(404, "Integration link not found")
    for field, value in details.model_dump(mode="json").items():
        setattr(link, field, value)
    db.commit()
    db.refresh(link)
    return link


@router.delete("/{course_id}/{link_id}", status_code=204)
def remove_integration(course_id: int, link_id: int, db: Session = Depends(get_db),
                       user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    course_access(db, user, course_id, manage=True)
    if not db.query(CourseIntegration).filter_by(id=link_id, course_id=course_id).delete():
        raise HTTPException(404, "Integration link not found")
    db.commit()
    return Response(status_code=204)
