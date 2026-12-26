from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from jose import JWTError
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased
from app.database import get_db
from app.models.course import Course, Enrollment
from app.models.erp import ERPIntegration
from app.models.institution import Institution, InstitutionStatus, InstitutionType, Department
from app.models.training import TrainingBatch, TrainingBatchEnrollment, TrainingLesson, TrainingModule
from app.models.user import User, UserRole
from app.schemas.institution import (InstitutionGradingUpdate, InstitutionProfile, InstitutionRegistrationProfile, InstitutionOut,
                                     InstitutionThemeUpdate, DepartmentCreate, DepartmentOut)
from app.schemas.user import UserCreate, UserOut
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.core.deps import get_current_user, require_roles
from app.core.access import tenant
from app.config import settings
from app.core.institution_domains import request_login_host, institution_for_host
from app.core.institution_ownership import create_ownership_challenge, registration_domain, verify_ownership_challenge
from app.core.institution_features import FEATURES_BY_TYPE, MAX_FEATURE_REQUESTS, feature_options

router = APIRouter(prefix="/institutions", tags=["institutions"])
APPLICATION_PURPOSE = "institution_application_status"
APPLICATION_RECEIPT_LIFETIME = timedelta(days=30)


class InstitutionRegistration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    institution: InstitutionRegistrationProfile
    administrator: UserCreate
    ownership_challenge: str = Field(default="", max_length=2048)
    requested_features: list[str] | None = Field(default=None, max_length=MAX_FEATURE_REQUESTS)

    def validate_requested_features(self) -> list[str] | None:
        if self.requested_features is None:
            return None
        chosen = set(self.requested_features)
        allowed = [key for key, _, _ in FEATURES_BY_TYPE[self.institution.institution_type]]
        if len(chosen) != len(self.requested_features) or not chosen.issubset(allowed):
            raise HTTPException(422, "Choose distinct features available for your institution type")
        return [key for key in allowed if key in chosen]


class OwnershipChallengeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    institution_email: EmailStr
    administrator_email: EmailStr


class InstitutionRegistrationOut(UserOut):
    application_receipt: str


class ApplicationStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    receipt: str = Field(min_length=1, max_length=2048)


class ApplicationStatus(BaseModel):
    institution_name: str
    status: InstitutionStatus


def registration_result(user: User) -> InstitutionRegistrationOut:
    receipt = create_access_token({
        "purpose": APPLICATION_PURPOSE,
        "institution_id": user.institution_id,
        "applicant_id": user.id,
        "domain": user.institution.email_domain,
        "verified_at": verification_timestamp(user.institution),
    }, expires_delta=APPLICATION_RECEIPT_LIFETIME)
    return InstitutionRegistrationOut(**UserOut.model_validate(user).model_dump(), application_receipt=receipt)


def verification_timestamp(institution: Institution) -> str | None:
    value = institution.ownership_verified_at
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


@router.get("/registration-features")
def registration_features():
    return {kind.value: feature_options(kind) for kind in FEATURES_BY_TYPE}


@router.post("/registration-challenge")
def registration_challenge(payload: OwnershipChallengeRequest, request: Request, response: Response):
    if request_login_host(request):
        raise HTTPException(403, "Register new institutions from the main EKEEKRTA site")
    response.headers["Cache-Control"] = "no-store"
    return create_ownership_challenge(payload.institution_email.lower(), payload.administrator_email.lower())


@router.post("/register", response_model=InstitutionRegistrationOut, status_code=201)
def register_institution(payload: InstitutionRegistration, request: Request, response: Response,
                         db: Session = Depends(get_db)):
    """Create a pending application. Universities must first prove DNS control."""
    if request_login_host(request):
        raise HTTPException(403, "Register new institutions from the main EKEEKRTA site")
    response.headers["Cache-Control"] = "no-store"
    profile, admin = payload.institution, payload.administrator
    requested_features = payload.validate_requested_features()
    institution_email = str(profile.email).lower()
    domain = registration_domain(institution_email, admin.email)
    if len(admin.password) < 12:
        raise HTTPException(422, "Administrator password must contain at least 12 characters")
    if admin.department:
        raise HTTPException(422, "Create departments after institution registration")
    verified_at = None
    if profile.institution_type == InstitutionType.university:
        if not payload.ownership_challenge:
            raise HTTPException(422, "Request a domain verification record before submitting your registration")
        verify_ownership_challenge(institution_email, admin.email, payload.ownership_challenge)
        verified_at = datetime.now(timezone.utc)
    existing = db.query(Institution).filter(Institution.email_domain == domain).with_for_update().first()
    if existing:
        if existing.status == InstitutionStatus.pending.value:
            applicant = db.query(User).filter(
                User.institution_id == existing.id, User.role == UserRole.admin, User.email == admin.email,
            ).first()
            if (applicant and (existing.email or "").lower() == institution_email
                    and verify_password(admin.password, applicant.hashed_password)):
                if existing.institution_type != profile.institution_type.value:
                    raise HTTPException(409, "Select the institution type used in your original application")
                # Upgrade only legacy universities that still lack DNS verification.
                if existing.ownership_verified_at is None and verified_at is not None:
                    if requested_features is not None:
                        existing.requested_features = requested_features
                    existing.ownership_verified_at = verified_at
                    db.commit()
                    db.refresh(applicant)
                return registration_result(applicant)
        raise HTTPException(409, "This domain is already registered. Use the original pending application details or contact EKEEKRTA support.")

    values = profile.model_dump(mode="json")
    values["email"] = institution_email
    institution = Institution(**values, email_domain=domain, status=InstitutionStatus.pending.value,
                              ownership_verified_at=verified_at, requested_features=requested_features)
    try:
        db.add(institution)
        db.flush()
        user = User(name=admin.name, email=admin.email, hashed_password=hash_password(admin.password),
                    role=UserRole.admin, institution_id=institution.id)
        db.add(user)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Institution domain or account email is already registered. Contact the existing administrator.") from None
    db.refresh(user)
    return registration_result(user)


@router.post("/application-status", response_model=ApplicationStatus)
def application_status(payload: ApplicationStatusRequest, request: Request, response: Response,
                       db: Session = Depends(get_db)):
    if request_login_host(request):
        raise HTTPException(403, "Check your application from the main EKEEKRTA site")
    invalid = HTTPException(404, "This application receipt is invalid or expired")
    try:
        claims = decode_access_token(payload.receipt)
    except JWTError:
        raise invalid from None
    if (claims.get("purpose") != APPLICATION_PURPOSE or type(claims.get("institution_id")) is not int
            or type(claims.get("applicant_id")) is not int):
        raise invalid
    applicant = db.query(User).filter_by(id=claims["applicant_id"], institution_id=claims["institution_id"],
                                         role=UserRole.admin).first()
    if not applicant or not applicant.institution:
        raise invalid
    institution = applicant.institution
    verified_at = verification_timestamp(institution)
    if (claims.get("domain") != institution.email_domain or "verified_at" not in claims
            or claims["verified_at"] != verified_at
            or (verified_at is None and institution.institution_type != InstitutionType.training_institution.value)):
        raise invalid
    response.headers["Cache-Control"] = "no-store"
    return ApplicationStatus(institution_name=applicant.institution.name, status=applicant.institution.status)


@router.get("/login-profile")
def login_profile(request: Request, response: Response, db: Session = Depends(get_db)):
    host = request_login_host(request)
    if not host:
        raise HTTPException(404, "An institution login address is required")
    institution = institution_for_host(host, db)
    # The same API URL serves different hostname contexts; never cache branding
    # by URL alone at a shared proxy or CDN.
    response.headers["Cache-Control"] = "no-store"
    # Public branding only: no contact details, account list or internal IDs.
    return {"name": institution.name, "logo_url": institution.logo_url,
            "email_domain": institution.email_domain, "login_host": host}


@router.get("/current/login-address")
def login_address(user: User = Depends(require_roles(UserRole.admin))):
    domain = user.institution.email_domain
    host = f"ekeekrta.{domain}"
    return {"url": f"https://{host}/login",
            "configured": settings.institution_login_hosts.get(host) == domain}


@router.get("/current/onboarding")
def current_onboarding(response: Response, db: Session = Depends(get_db),
                       user: User = Depends(require_roles(UserRole.admin))):
    institution_id = tenant(user)
    institution = user.institution
    accounts = db.query(User).filter(User.institution_id == institution_id)
    courses = db.query(Course).filter(Course.institution_id == institution_id)
    faculty = aliased(User)
    instructor_courses = courses.join(faculty, Course.faculty_id == faculty.id).filter(
        faculty.institution_id == institution_id, faculty.role == UserRole.faculty,
    )
    readiness = {
        "department": db.query(Department.id).filter_by(institution_id=institution_id).first() is not None,
        "instructor": accounts.filter_by(role=UserRole.faculty).first() is not None,
        "student": accounts.filter_by(role=UserRole.student).first() is not None,
        "logo": bool(institution.logo_url),
        "requested_features": [option for option in feature_options(InstitutionType(institution.institution_type))
                               if option["id"] in (institution.requested_features or [])],
        "login_address": login_address(user),
    }
    if institution.institution_type == InstitutionType.training_institution.value:
        batches = db.query(TrainingBatch).join(Course, TrainingBatch.course_id == Course.id).join(
            faculty, TrainingBatch.trainer_id == faculty.id,
        ).filter(TrainingBatch.institution_id == institution_id, Course.institution_id == institution_id,
                 faculty.institution_id == institution_id, faculty.role == UserRole.faculty)
        learner = aliased(User)
        learner_batches = batches.join(
            TrainingBatchEnrollment, TrainingBatchEnrollment.batch_id == TrainingBatch.id,
        ).join(learner, TrainingBatchEnrollment.student_id == learner.id).filter(
                 learner.institution_id == institution_id, learner.role == UserRole.student,
                 TrainingBatchEnrollment.status.in_(("active", "completed")))
        teaching_batch = batches.filter(TrainingBatch.status.in_(("planned", "active"))).order_by(
            TrainingBatch.start_date, TrainingBatch.id,
        ).first()
        published_lessons = batches.join(TrainingModule).join(TrainingLesson).filter(TrainingModule.published.is_(True))
        readiness.update(program=courses.first() is not None, batch=batches.first() is not None,
                         setup_batch_id=teaching_batch.id if teaching_batch else None,
                         enrollment=learner_batches.first() is not None, lesson=published_lessons.first() is not None)
    else:
        learner = aliased(User)
        enrolled_courses = instructor_courses.join(Enrollment, Enrollment.course_id == Course.id).join(
            learner, Enrollment.student_id == learner.id,
        ).filter(
            learner.institution_id == institution_id, learner.role == UserRole.student,
        )
        integration = db.query(ERPIntegration).filter_by(institution_id=institution_id).first()
        readiness.update(course=instructor_courses.first() is not None, enrollment=enrolled_courses.first() is not None,
                         hod=accounts.filter_by(role=UserRole.hod).first() is not None,
                         erp_enabled=bool(integration and integration.enabled),
                         erp_test_success=integration.last_test_success if integration else None)
    response.headers["Cache-Control"] = "private, no-store"
    return readiness


@router.get("/current", response_model=InstitutionOut)
def current_institution(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return db.get(Institution, tenant(user))


@router.patch("/current", response_model=InstitutionOut)
def update_institution(payload: InstitutionProfile, db: Session = Depends(get_db),
                       user: User = Depends(require_roles(UserRole.admin))):
    institution = db.get(Institution, tenant(user))
    if str(payload.email).lower().split("@")[-1] != institution.email_domain:
        raise HTTPException(422, "Contact email must use your registered institution domain")
    for key, value in payload.model_dump(mode="json").items():
        setattr(institution, key, value)
    db.commit()
    db.refresh(institution)
    return institution


@router.patch("/current/theme", response_model=InstitutionOut)
def update_institution_theme(payload: InstitutionThemeUpdate, db: Session = Depends(get_db),
                             user: User = Depends(require_roles(UserRole.admin))):
    institution = db.get(Institution, tenant(user))
    institution.default_theme = payload.default_theme
    db.commit()
    db.refresh(institution)
    return institution


@router.patch("/current/grading", response_model=InstitutionOut)
def update_institution_grading(payload: InstitutionGradingUpdate, db: Session = Depends(get_db),
                               user: User = Depends(require_roles(UserRole.admin))):
    institution = db.get(Institution, tenant(user))
    institution.grading_scale_max = payload.grading_scale_max
    institution.passing_grade_point = payload.passing_grade_point
    db.commit()
    db.refresh(institution)
    return institution


@router.get("/departments", response_model=list[DepartmentOut])
def departments(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    query = db.query(Department).filter(Department.institution_id == tenant(user))
    if user.role == UserRole.hod:
        query = query.filter(Department.name == user.department)
    return query.order_by(Department.name).all()


@router.post("/departments", response_model=DepartmentOut, status_code=201)
def create_department(payload: DepartmentCreate, db: Session = Depends(get_db),
                      user: User = Depends(require_roles(UserRole.admin))):
    if db.query(Department).filter(Department.institution_id == tenant(user),
                                   func.lower(Department.name) == payload.name.lower()).first():
        raise HTTPException(409, "Department already exists")
    department = Department(name=payload.name, institution_id=tenant(user))
    db.add(department)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Department already exists") from None
    db.refresh(department)
    return department
