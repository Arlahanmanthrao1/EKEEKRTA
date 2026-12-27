import csv
import hashlib
import io
import os
import secrets
from pathlib import Path
from uuid import uuid4
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, Response, UploadFile
from jose import JWTError
from pydantic import BaseModel, Field
from sqlalchemy import and_, case, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.access import tenant
from app.core.deps import ensure_institution_active, get_current_user, require_roles
from app.core.recording_storage import recording_path, recording_root, stream_private_recording
from app.core.security import create_access_token, decode_access_token
from app.database import get_db
from app.integrations.google_drive import (DriveUploadError, recording_drive_connection, refresh_access_token,
                                           stream_drive_recording, validate_drive_folder, validate_recording_file)
from app.models.assignment import Assignment, Submission
from app.models.ai import AILectureRecording
from app.models.attendance import Attendance, ClassSession
from app.models.course import Course, Enrollment
from app.models.institution import InstitutionType
from app.models.quiz import Quiz, QuizAttempt
from app.models.scheduled_class import ScheduledClass
from app.routers.schedule import as_utc, plan_data
from app.models.training import (TrainingBatch, TrainingBatchEnrollment, TrainingCertificate,
                                 TrainingLesson, TrainingLessonCompletion, TrainingModule)
from app.models.user import User, UserRole
from app.schemas.training import (BatchEnrollmentCreate, BatchEnrollmentOut, CertificateOut,
                                  TrainingBatchCreate, TrainingBatchOut, TrainingBatchUpdate,
                                  TrainingLessonCreate, TrainingLessonUpdate, TrainingModuleCreate, TrainingModuleOut,
                                  TrainingOrderUpdate,
                                  TrainingModuleUpdate)

router = APIRouter(prefix="/training", tags=["training institutions"])
PLAYBACK_TTL = timedelta(hours=1)


def _require_training(user: User) -> None:
    if not user.institution or user.institution.institution_type != InstitutionType.training_institution.value:
        raise HTTPException(404, "Training workspace is not available for this institution")


def _batch_query(db: Session, user: User):
    _require_training(user)
    query = db.query(TrainingBatch).filter(TrainingBatch.institution_id == tenant(user))
    if user.role == UserRole.faculty:
        query = query.filter(TrainingBatch.trainer_id == user.id)
    elif user.role == UserRole.student:
        query = query.filter(TrainingBatch.id.in_(db.query(TrainingBatchEnrollment.batch_id).filter(
            TrainingBatchEnrollment.student_id == user.id,
            TrainingBatchEnrollment.status.in_(["active", "completed"]),
        )))
    elif user.role != UserRole.admin:
        query = query.filter(False)
    return query


def _batch(db: Session, user: User, batch_id: int, manage: bool = False, lock: bool = False) -> TrainingBatch:
    query = _batch_query(db, user).filter(TrainingBatch.id == batch_id)
    batch = (query.with_for_update() if lock else query).first()
    if not batch:
        raise HTTPException(404, "Training batch not found")
    if manage and user.role not in (UserRole.admin, UserRole.faculty):
        raise HTTPException(403, "You cannot manage this training batch")
    return batch


def _completed_classes():
    return and_(ClassSession.training_batch_id == TrainingBatch.id, ClassSession.course_id == TrainingBatch.course_id,
                ClassSession.ended_at.is_not(None), ClassSession.tracks_attendance.is_(True))


@router.get("/attendance")
def training_attendance(response: Response, detailed: bool = False, db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    """Only finalized classes contribute to attendance for the authorized batch memberships."""
    allowed = _batch_query(db, user).with_entities(TrainingBatch.id).subquery()
    allowed_ids = select(allowed.c.id)
    membership = db.query(TrainingBatchEnrollment).join(User, TrainingBatchEnrollment.student_id == User.id).filter(
        TrainingBatchEnrollment.status.in_(("active", "completed")), User.role == UserRole.student,
        User.institution_id == tenant(user), TrainingBatchEnrollment.batch_id.in_(allowed_ids),
    )
    own = user.role == UserRole.student
    if own:
        membership = membership.filter(TrainingBatchEnrollment.student_id == user.id)
    members = membership.with_entities(
        TrainingBatchEnrollment.batch_id, TrainingBatchEnrollment.student_id, TrainingBatchEnrollment.enrolled_at,
    ).subquery()
    class_counts = dict(db.query(TrainingBatch.id, func.count(ClassSession.id)).join(
        ClassSession, _completed_classes(),
    ).filter(TrainingBatch.id.in_(allowed_ids)).group_by(TrainingBatch.id).all())
    present = db.query(Attendance.id).filter(
        Attendance.session_id == ClassSession.id, Attendance.student_id == members.c.student_id,
        Attendance.present.is_(True),
    ).correlate(ClassSession, members).exists()
    counts = db.query(TrainingBatch.id, func.count(ClassSession.id), func.sum(case((present, 1), else_=0))).join(
        members, members.c.batch_id == TrainingBatch.id,
    ).join(
        ClassSession, and_(_completed_classes(), ClassSession.scheduled_at >= members.c.enrolled_at),
    ).group_by(TrainingBatch.id)
    by_batch = {batch_id: (expected, attended) for batch_id, expected, attended in counts.all()}

    def attendance_counts(expected: int, attended: int) -> dict:
        return {"expected": expected, "attended": attended, "missed": expected - attended,
                "percentage": round(100 * attended / expected, 1) if expected else None}

    learners_by_batch = {}
    if detailed and not own:
        learner_counts = {(batch_id, student_id): (expected, attended)
                          for batch_id, expected, attended, student_id in counts.add_columns(
                              members.c.student_id,
                          ).group_by(members.c.student_id)}
        for batch_id, student_id, name in membership.with_entities(
            TrainingBatchEnrollment.batch_id, User.id, User.name,
        ).order_by(User.name, User.id):
            expected, attended = learner_counts.get((batch_id, student_id), (0, 0))
            learners_by_batch.setdefault(batch_id, []).append({
                "id": student_id, "name": name, **attendance_counts(expected, attended),
            })
    rows = []
    for batch in _batch_query(db, user).order_by(TrainingBatch.start_date.desc(), TrainingBatch.id.desc()):
        expected, attended = by_batch.get(batch.id, (0, 0))
        rows.append({"batch_id": batch.id, "name": batch.name, "code": batch.code,
                     "held": expected if own else class_counts.get(batch.id, 0),
                     **attendance_counts(expected, attended),
                     "learners": learners_by_batch.get(batch.id, [])})
    response.headers["Cache-Control"] = "private, no-store"
    totals = attendance_counts(sum(row["expected"] for row in rows), sum(row["attended"] for row in rows))
    return {"held": sum(row["held"] for row in rows), **totals, "batches": rows}


def _batch_data(db: Session, batch: TrainingBatch) -> dict:
    learners = db.query(func.count(TrainingBatchEnrollment.id)).filter(
        TrainingBatchEnrollment.batch_id == batch.id,
        TrainingBatchEnrollment.status.in_(["active", "completed"]),
    ).scalar() or 0
    return {
        "id": batch.id, "institution_id": batch.institution_id, "course_id": batch.course_id,
        "trainer_id": batch.trainer_id, "name": batch.name, "code": batch.code,
        "start_date": batch.start_date, "end_date": batch.end_date, "status": batch.status,
        "capacity": batch.capacity, "certificate_enabled": batch.certificate_enabled,
        "certificate_min_progress": batch.certificate_min_progress,
        "certificate_min_attendance": batch.certificate_min_attendance,
        "created_at": batch.created_at, "course_name": batch.course.name,
        "course_code": batch.course.code, "trainer_name": batch.trainer.name,
        "learner_count": learners,
    }


def _trainer(db: Session, user: User, trainer_id: int | None) -> User:
    selected = user.id if user.role == UserRole.faculty else trainer_id
    if not selected:
        raise HTTPException(422, "Select a trainer")
    trainer = db.query(User).filter(
        User.id == selected, User.institution_id == tenant(user), User.role == UserRole.faculty
    ).first()
    if not trainer:
        raise HTTPException(422, "Trainer does not belong to this institution")
    if user.role == UserRole.faculty and trainer.id != user.id:
        raise HTTPException(403, "Trainers can create batches only for themselves")
    return trainer


def _ensure_course_enrollment(db: Session, batch: TrainingBatch, student_id: int) -> None:
    if not db.query(Enrollment).filter_by(course_id=batch.course_id, student_id=student_id).first():
        db.add(Enrollment(course_id=batch.course_id, student_id=student_id))


def _enroll(db: Session, batch: TrainingBatch, student: User) -> tuple[TrainingBatchEnrollment, bool]:
    if student.role != UserRole.student or student.institution_id != batch.institution_id:
        raise HTTPException(422, "Learner does not belong to this training institution")
    if batch.course.department and (student.department or "").lower() != batch.course.department.lower():
        raise HTTPException(422, "Learner belongs to a different domain")
    existing = db.query(TrainingBatchEnrollment).filter_by(batch_id=batch.id, student_id=student.id).first()
    if existing and existing.status != "withdrawn":
        _ensure_course_enrollment(db, batch, student.id)
        return existing, False
    active = db.query(func.count(TrainingBatchEnrollment.id)).filter(
        TrainingBatchEnrollment.batch_id == batch.id,
        TrainingBatchEnrollment.status.in_(["active", "completed"]),
    ).scalar() or 0
    if active >= batch.capacity:
        raise HTTPException(409, "Batch capacity has been reached")
    record = existing or TrainingBatchEnrollment(batch_id=batch.id, student_id=student.id)
    record.status = "active"
    record.completed_at = None
    db.add(record)
    _ensure_course_enrollment(db, batch, student.id)
    return record, True


@router.get("/batches", response_model=list[TrainingBatchOut])
def list_batches(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = _batch_query(db, user).options(joinedload(TrainingBatch.course), joinedload(TrainingBatch.trainer)).order_by(
        TrainingBatch.start_date.desc(), TrainingBatch.id.desc()).all()
    return [_batch_data(db, row) for row in rows]


@router.post("/batches", response_model=TrainingBatchOut, status_code=201)
def create_batch(payload: TrainingBatchCreate, db: Session = Depends(get_db),
                 user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    _require_training(user)
    course = db.query(Course).filter(Course.id == payload.course_id, Course.institution_id == tenant(user)).first()
    if not course:
        raise HTTPException(422, "Training program does not belong to this institution")
    trainer = _trainer(db, user, payload.trainer_id)
    if course.department and trainer.department != course.department:
        raise HTTPException(422, "Trainer and program must belong to the same domain")
    values = payload.model_dump()
    values["trainer_id"] = trainer.id
    batch = TrainingBatch(**values, institution_id=tenant(user))
    db.add(batch)
    try:
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Batch code already exists in this institution") from None
    db.refresh(batch)
    return _batch_data(db, batch)


@router.get("/batches/{batch_id}", response_model=TrainingBatchOut)
def get_batch(batch_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = _batch(db, user, batch_id)
    return _batch_data(db, batch)


@router.patch("/batches/{batch_id}", response_model=TrainingBatchOut)
def update_batch(batch_id: int, payload: TrainingBatchUpdate, db: Session = Depends(get_db),
                 user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True, lock=True)
    values = payload.model_dump(exclude_unset=True)
    if any(value is None for value in values.values()):
        raise HTTPException(422, "Batch settings cannot be set to null")
    if "trainer_id" in values:
        if user.role != UserRole.admin:
            raise HTTPException(403, "Only administrators can reassign trainers")
        trainer = _trainer(db, user, values["trainer_id"])
        if batch.course.department and trainer.department != batch.course.department:
            raise HTTPException(422, "Trainer and program must belong to the same domain")
    for key, value in values.items():
        setattr(batch, key, value)
    if batch.end_date < batch.start_date:
        raise HTTPException(422, "Batch end date must be on or after its start date")
    learner_count = db.query(func.count(TrainingBatchEnrollment.id)).filter(
        TrainingBatchEnrollment.batch_id == batch.id,
        TrainingBatchEnrollment.status.in_(["active", "completed"])).scalar() or 0
    if batch.capacity < learner_count:
        raise HTTPException(422, "Capacity cannot be lower than current enrollment")
    if batch.status == "completed":
        db.query(TrainingBatchEnrollment).filter_by(batch_id=batch.id, status="active").update({
            TrainingBatchEnrollment.status: "completed",
            TrainingBatchEnrollment.completed_at: datetime.now(timezone.utc),
        }, synchronize_session=False)
    db.commit(); db.refresh(batch)
    return _batch_data(db, batch)


@router.get("/batches/{batch_id}/learners", response_model=list[BatchEnrollmentOut])
def list_learners(batch_id: int, db: Session = Depends(get_db),
                  user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True)
    rows = db.query(TrainingBatchEnrollment).options(joinedload(TrainingBatchEnrollment.student)).filter(
        TrainingBatchEnrollment.batch_id == batch.id).order_by(TrainingBatchEnrollment.enrolled_at).all()
    return [{"id": row.id, "batch_id": row.batch_id, "student_id": row.student_id,
             "status": row.status, "enrolled_at": row.enrolled_at, "completed_at": row.completed_at,
             "student_name": row.student.name, "student_email": row.student.email,
             "institutional_id": row.student.institutional_id} for row in rows]


@router.get("/batches/{batch_id}/available-learners")
def available_learners(batch_id: int, db: Session = Depends(get_db),
                       user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True)
    enrolled = db.query(TrainingBatchEnrollment.student_id).filter(
        TrainingBatchEnrollment.batch_id == batch.id,
        TrainingBatchEnrollment.status.in_(["active", "completed"]),
    )
    query = db.query(User).filter(
        User.institution_id == batch.institution_id,
        User.role == UserRole.student,
        ~User.id.in_(enrolled),
    )
    if batch.course.department:
        query = query.filter(func.lower(User.department) == batch.course.department.lower())
    return [{"id": row.id, "name": row.name, "email": row.email,
             "institutional_id": row.institutional_id, "department": row.department}
            for row in query.order_by(User.name, User.id).limit(2000).all()]


@router.post("/batches/{batch_id}/learners", response_model=BatchEnrollmentOut, status_code=201)
def add_learner(batch_id: int, payload: BatchEnrollmentCreate, db: Session = Depends(get_db),
                user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True, lock=True)
    student = db.get(User, payload.student_id)
    record, created = _enroll(db, batch, student) if student else (None, False)
    if not student:
        raise HTTPException(404, "Learner not found")
    db.commit(); db.refresh(record)
    if not created:
        raise HTTPException(409, "Learner is already enrolled in this batch")
    return {"id": record.id, "batch_id": record.batch_id, "student_id": student.id,
            "status": record.status, "enrolled_at": record.enrolled_at, "completed_at": None,
            "student_name": student.name, "student_email": student.email,
            "institutional_id": student.institutional_id}


@router.post("/batches/{batch_id}/learners/csv")
async def import_learners_csv(batch_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
                              user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    data = await file.read(1_000_001)
    batch = _batch(db, user, batch_id, manage=True, lock=True)
    if len(data) > 1_000_000:
        raise HTTPException(413, "CSV exceeds the 1 MB limit")
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    except UnicodeDecodeError:
        raise HTTPException(422, "CSV must use UTF-8 encoding") from None
    fields = {str(value).strip().lower() for value in (reader.fieldnames or [])}
    if not fields.intersection({"email", "institutional_id"}):
        raise HTTPException(422, "CSV requires an email or institutional_id column")
    added, existing, errors, seen = 0, 0, [], set()
    for line, raw in enumerate(reader, start=2):
        row = {str(key).strip().lower(): (value or "").strip() for key, value in raw.items() if key}
        email, official_id = row.get("email", "").lower(), row.get("institutional_id", "")
        identity = (email, official_id)
        if not any(identity) or identity in seen:
            errors.append({"line": line, "error": "Missing or duplicate learner identity"}); continue
        seen.add(identity)
        query = db.query(User).filter(User.institution_id == tenant(user), User.role == UserRole.student)
        if email:
            query = query.filter(User.email == email)
        if official_id:
            query = query.filter(User.institutional_id == official_id)
        student = query.first()
        if not student:
            errors.append({"line": line, "error": "Learner account not found"}); continue
        try:
            _, created = _enroll(db, batch, student)
            added += int(created); existing += int(not created)
            db.flush()
        except HTTPException as error:
            errors.append({"line": line, "error": error.detail})
    db.commit()
    return {"added": added, "already_enrolled": existing, "errors": errors,
            "processed": added + existing + len(errors)}


@router.delete("/batches/{batch_id}/learners/{student_id}", status_code=204)
def remove_learner(batch_id: int, student_id: int, db: Session = Depends(get_db),
                   user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True, lock=True)
    record = db.query(TrainingBatchEnrollment).filter_by(batch_id=batch.id, student_id=student_id).first()
    if not record or record.status == "withdrawn":
        raise HTTPException(404, "Learner is not enrolled in this batch")
    record.status = "withdrawn"; record.completed_at = None
    other = db.query(TrainingBatchEnrollment).join(TrainingBatch).filter(
        TrainingBatchEnrollment.student_id == student_id,
        TrainingBatchEnrollment.status.in_(["active", "completed"]),
        TrainingBatch.course_id == batch.course_id,
        TrainingBatchEnrollment.batch_id != batch.id,
    ).first()
    if not other:
        db.query(Enrollment).filter_by(course_id=batch.course_id, student_id=student_id).delete()
    db.commit(); return Response(status_code=204)


@router.get("/batches/{batch_id}/modules", response_model=list[TrainingModuleOut])
def list_modules(batch_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = _batch(db, user, batch_id)
    query = db.query(TrainingModule).options(joinedload(TrainingModule.lessons)).filter(
        TrainingModule.batch_id == batch.id)
    if user.role == UserRole.student:
        query = query.filter(TrainingModule.published.is_(True))
    modules = query.order_by(TrainingModule.position).all()
    completed = set()
    if user.role == UserRole.student:
        completed = {value for (value,) in db.query(TrainingLessonCompletion.lesson_id).filter(
            TrainingLessonCompletion.student_id == user.id).all()}
    return [{"id": module.id, "batch_id": module.batch_id, "title": module.title,
             "description": module.description, "position": module.position, "published": module.published,
             "lessons": [{"id": lesson.id, "module_id": lesson.module_id, "title": lesson.title,
                           "description": lesson.description, "resource_url": lesson.resource_url,
                           "position": lesson.position, "estimated_minutes": lesson.estimated_minutes,
                           "required": lesson.required, "completed": lesson.id in completed}
                          for lesson in module.lessons]} for module in modules]


@router.post("/batches/{batch_id}/modules", response_model=TrainingModuleOut, status_code=201)
def create_module(batch_id: int, payload: TrainingModuleCreate, db: Session = Depends(get_db),
                  user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True)
    position = payload.position or ((db.query(func.max(TrainingModule.position)).filter_by(batch_id=batch.id).scalar() or 0) + 1)
    module = TrainingModule(batch_id=batch.id, **payload.model_dump(exclude={"position"}), position=position)
    db.add(module)
    try:
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Another module already uses this position") from None
    db.refresh(module)
    return {"id": module.id, "batch_id": module.batch_id, "title": module.title,
            "description": module.description, "position": module.position,
            "published": module.published, "lessons": []}


@router.patch("/modules/{module_id}", response_model=TrainingModuleOut)
def update_module(module_id: int, payload: TrainingModuleUpdate, db: Session = Depends(get_db),
                  user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    module = db.query(TrainingModule).options(joinedload(TrainingModule.lessons)).filter_by(id=module_id).first()
    if not module:
        raise HTTPException(404, "Module not found")
    _batch(db, user, module.batch_id, manage=True)
    for key, value in payload.model_dump(exclude_unset=True).items(): setattr(module, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Another module already uses this position") from None
    db.refresh(module)
    return {"id": module.id, "batch_id": module.batch_id, "title": module.title,
            "description": module.description, "position": module.position,
            "published": module.published, "lessons": module.lessons}


@router.put("/batches/{batch_id}/modules/order", status_code=204)
def reorder_modules(batch_id: int, payload: TrainingOrderUpdate, db: Session = Depends(get_db),
                    user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True)
    rows = db.query(TrainingModule).filter(TrainingModule.batch_id == batch.id).all()
    if len(payload.ordered_ids) != len(set(payload.ordered_ids)) or set(payload.ordered_ids) != {row.id for row in rows}:
        raise HTTPException(422, "Provide every module in this batch exactly once")
    by_id = {row.id: row for row in rows}
    for index, module_id in enumerate(payload.ordered_ids, start=1):
        by_id[module_id].position = -index
    db.flush()
    for index, module_id in enumerate(payload.ordered_ids, start=1):
        by_id[module_id].position = index
    db.commit()
    return Response(status_code=204)


@router.post("/modules/{module_id}/lessons", status_code=201)
def create_lesson(module_id: int, payload: TrainingLessonCreate, db: Session = Depends(get_db),
                  user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    module = db.get(TrainingModule, module_id)
    if not module:
        raise HTTPException(404, "Module not found")
    _batch(db, user, module.batch_id, manage=True)
    position = payload.position or ((db.query(func.max(TrainingLesson.position)).filter_by(module_id=module.id).scalar() or 0) + 1)
    values = payload.model_dump(exclude={"position"})
    if values.get("resource_url") is not None: values["resource_url"] = str(values["resource_url"])
    lesson = TrainingLesson(module_id=module.id, position=position, **values)
    db.add(lesson)
    try:
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Another lesson already uses this position") from None
    db.refresh(lesson)
    return lesson


@router.patch("/lessons/{lesson_id}")
def update_lesson(lesson_id: int, payload: TrainingLessonUpdate, db: Session = Depends(get_db),
                  user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    lesson = db.query(TrainingLesson).options(joinedload(TrainingLesson.module)).filter_by(id=lesson_id).first()
    if not lesson:
        raise HTTPException(404, "Lesson not found")
    _batch(db, user, lesson.module.batch_id, manage=True)
    values = payload.model_dump(exclude_unset=True)
    if values.get("resource_url") is not None:
        values["resource_url"] = str(values["resource_url"])
    for key, value in values.items():
        setattr(lesson, key, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback(); raise HTTPException(409, "Another lesson already uses this position") from None
    db.refresh(lesson)
    return lesson


@router.put("/modules/{module_id}/lessons/order", status_code=204)
def reorder_lessons(module_id: int, payload: TrainingOrderUpdate, db: Session = Depends(get_db),
                    user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    module = db.get(TrainingModule, module_id)
    if not module:
        raise HTTPException(404, "Module not found")
    _batch(db, user, module.batch_id, manage=True)
    rows = db.query(TrainingLesson).filter(TrainingLesson.module_id == module.id).all()
    if len(payload.ordered_ids) != len(set(payload.ordered_ids)) or set(payload.ordered_ids) != {row.id for row in rows}:
        raise HTTPException(422, "Provide every lesson in this module exactly once")
    by_id = {row.id: row for row in rows}
    for index, lesson_id in enumerate(payload.ordered_ids, start=1):
        by_id[lesson_id].position = -index
    db.flush()
    for index, lesson_id in enumerate(payload.ordered_ids, start=1):
        by_id[lesson_id].position = index
    db.commit()
    return Response(status_code=204)


class RecordingFolderIn(BaseModel):
    folder_id: str = Field(min_length=10, max_length=180)


class DriveRecordingIn(BaseModel):
    file_id: str = Field(min_length=10, max_length=180)
    permissions_confirmed: bool


@router.put("/batches/{batch_id}/recording-folder")
def set_recording_folder(batch_id: int, payload: RecordingFolderIn, db: Session = Depends(get_db),
                         user: User = Depends(require_roles(UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True)
    try:
        recording_drive_connection(db, user.id, batch.institution_id)
        folder = validate_drive_folder(db, user.id, payload.folder_id)
    except DriveUploadError as error:
        raise HTTPException(422, str(error).replace("_", " ")) from None
    batch = _batch(db, user, batch_id, manage=True, lock=True)
    batch.recording_drive_folder_id = folder["id"]
    db.commit()
    return {"configured": True}


def _is_drive_recording(item: AILectureRecording) -> bool:
    return bool(item.drive_file_id and item.drive_owner_id and item.drive_owner_email
                and item.drive_upload_status == "uploaded")


def _recording_available(item: AILectureRecording) -> bool:
    if _is_drive_recording(item):
        return True
    if os.getenv("VERCEL"):
        return False
    try:
        return recording_path(recording_root(), item.storage_key).is_file()
    except (OSError, ValueError):
        return False


@router.get("/recordings")
def learner_recordings(response: Response, before: int | None = Query(None, gt=0),
                       db: Session = Depends(get_db),
                       user: User = Depends(require_roles(UserRole.student))):
    allowed = _batch_query(db, user).with_entities(TrainingBatch.id)
    query = db.query(AILectureRecording, ClassSession, TrainingBatch, ScheduledClass.title).join(
        ClassSession, ClassSession.id == AILectureRecording.session_id).join(
        TrainingBatch, and_(ClassSession.training_batch_id == TrainingBatch.id,
                            ClassSession.course_id == TrainingBatch.course_id,
                            ClassSession.ended_at.is_not(None))).outerjoin(
        ScheduledClass, ScheduledClass.session_id == ClassSession.id).filter(
        TrainingBatch.id.in_(allowed), AILectureRecording.institution_id == TrainingBatch.institution_id,
        AILectureRecording.course_id == TrainingBatch.course_id,
        AILectureRecording.learner_visible.is_(True), AILectureRecording.deleted_at.is_(None))
    if before is not None:
        query = query.filter(AILectureRecording.id < before)
    rows = query.order_by(AILectureRecording.id.desc()).limit(101).all()
    response.headers["Cache-Control"] = "private, no-store"
    return {"recordings": [
        {"session_id": session.id, "batch_id": batch.id, "batch_name": batch.name,
         "title": title or "Class session", "scheduled_at": session.scheduled_at}
        for item, session, batch, title in rows[:100] if _recording_available(item)
    ], "next_before": rows[99][0].id if len(rows) > 100 else None}


@router.put("/batches/{batch_id}/classes/{session_id}/drive-recording")
def attach_drive_recording(batch_id: int, session_id: int, payload: DriveRecordingIn,
                           db: Session = Depends(get_db),
                           user: User = Depends(require_roles(UserRole.faculty))):
    if not payload.permissions_confirmed:
        raise HTTPException(422, "Confirm permission to share this recording with the batch")
    batch = _batch(db, user, batch_id, manage=True)
    session = db.get(ClassSession, session_id)
    if (not session or session.training_batch_id != batch.id or session.course_id != batch.course_id
            or not session.ended_at):
        raise HTTPException(404, "Ended batch class was not found")
    file, owner_email = _drive_file_for_trainer(db, user, batch, payload.file_id)
    batch = _batch(db, user, batch_id, manage=True, lock=True)
    return _save_drive_recording(db, user, batch, session, file, owner_email)


@router.put("/batches/{batch_id}/scheduled-classes/{plan_id}/drive-recording")
def attach_scheduled_drive_recording(batch_id: int, plan_id: int, payload: DriveRecordingIn,
                                     db: Session = Depends(get_db),
                                     user: User = Depends(require_roles(UserRole.faculty))):
    if not payload.permissions_confirmed:
        raise HTTPException(422, "Confirm permission to share this recording with the batch")
    batch = _batch(db, user, batch_id, manage=True)
    plan = db.query(ScheduledClass).filter_by(id=plan_id, training_batch_id=batch.id,
                                             course_id=batch.course_id).first()
    if not plan or plan.provider == "ekeekrta" or plan.cancelled_at:
        raise HTTPException(404, "External batch class was not found")
    now = datetime.now(timezone.utc)
    if as_utc(plan.starts_at) >= now:
        raise HTTPException(409, "Attach the recording after the class has taken place")
    file, owner_email = _drive_file_for_trainer(db, user, batch, payload.file_id)
    batch = _batch(db, user, batch_id, manage=True, lock=True)
    plan = db.query(ScheduledClass).filter_by(id=plan_id, training_batch_id=batch.id,
        course_id=batch.course_id, cancelled_at=None).populate_existing().with_for_update().first()
    if not plan:
        raise HTTPException(404, "External batch class was not found")
    if not plan.session_id:
        session = ClassSession(course_id=batch.course_id, training_batch_id=batch.id,
            jitsi_room_id=f"external-{uuid4().hex}", scheduled_at=plan.starts_at, ended_at=now,
            tracks_attendance=False, fullscreen_required=False)
        db.add(session)
        db.flush()
        plan.session_id = session.id
    return _save_drive_recording(db, user, batch, db.get(ClassSession, plan.session_id), file, owner_email)


def _drive_file_for_trainer(db, user, batch, file_id):
    try:
        connection = recording_drive_connection(db, user.id, batch.institution_id)
        return validate_recording_file(db, connection, file_id), connection.google_email
    except DriveUploadError as error:
        raise HTTPException(422, str(error).replace("_", " ")) from None


def _save_drive_recording(db, user, batch, session, file, owner_email):
    item = db.query(AILectureRecording).filter_by(session_id=session.id).with_for_update().first()
    if item and (item.institution_id != batch.institution_id or item.course_id != batch.course_id
                 or (not item.deleted_at and (item.status != "drive_attached" or item.drive_owner_id != user.id))):
        raise HTTPException(409, "This class already has a recording from a different source")
    if not item:
        item = AILectureRecording(institution_id=batch.institution_id, course_id=batch.course_id,
                                  session_id=session.id)
        db.add(item)
    suffix = ".mp4" if file["mimeType"] == "video/mp4" else ".webm"
    item.uploaded_by = user.id
    item.original_filename = Path((file.get("name") or "recording").replace(chr(92), "/")).name[:180]
    item.content_type = file["mimeType"]
    item.storage_key = f"{uuid4().hex}{suffix}"
    item.size_bytes = file["size"]
    item.sha256 = file.get("sha256Checksum") or ""
    item.status = "drive_attached"
    item.drive_upload_status = "uploaded"
    item.drive_file_id = file["id"]
    item.drive_owner_id = user.id
    item.drive_owner_email = owner_email
    item.drive_web_url = item.drive_error_code = None
    item.drive_uploaded_at = datetime.now(timezone.utc)
    item.learner_visible = True
    item.deleted_at = None
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "A recording was added to this class concurrently") from None
    return {"recording_available": True}


@router.get("/batches/{batch_id}/classes")
def batch_classes(batch_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = _batch(db, user, batch_id)
    plans = db.query(ScheduledClass).filter(ScheduledClass.training_batch_id == batch.id).order_by(
        ScheduledClass.starts_at.desc()).limit(200).all()
    sessions = db.query(ClassSession).filter(ClassSession.training_batch_id == batch.id).order_by(
        ClassSession.scheduled_at.desc()).limit(200).all()
    available_ids = set()
    private_ids = set()
    rows = db.query(AILectureRecording).filter(
        AILectureRecording.session_id.in_([row.id for row in sessions if row.ended_at]),
        AILectureRecording.institution_id == batch.institution_id,
        AILectureRecording.course_id == batch.course_id,
        AILectureRecording.deleted_at.is_(None),
    ).all()
    drive_status = {}
    for item in rows:
        if user.role in (UserRole.admin, UserRole.faculty):
            drive_status[item.session_id] = item.drive_upload_status
        if _recording_available(item):
            if item.learner_visible:
                available_ids.add(item.session_id)
            elif user.role in (UserRole.admin, UserRole.faculty):
                private_ids.add(item.session_id)
    return {
        "recording_upload_available": not os.getenv("VERCEL") and user.role in (UserRole.admin, UserRole.faculty),
        "recording_folder_configured": bool(batch.recording_drive_folder_id) if user.role == UserRole.faculty else False,
        "recording_folder_id": batch.recording_drive_folder_id if user.role == UserRole.faculty else None,
        "scheduled": [plan_data(row) for row in plans],
        "sessions": [{"id": row.id, "course_id": row.course_id,
                      "training_batch_id": row.training_batch_id,
                      "scheduled_at": row.scheduled_at, "ended_at": row.ended_at,
                      "recording_available": row.id in available_ids,
                      "recording_awaiting_share": row.id in private_ids,
                      "drive_upload_status": drive_status.get(row.id)}
                     for row in sessions],
    }


def _batch_recording(db: Session, batch: TrainingBatch, session_id: int) -> AILectureRecording:
    item = db.query(AILectureRecording).join(ClassSession, ClassSession.id == AILectureRecording.session_id).filter(
        ClassSession.id == session_id, ClassSession.training_batch_id == batch.id,
        ClassSession.course_id == batch.course_id, ClassSession.ended_at.is_not(None),
        AILectureRecording.institution_id == batch.institution_id,
        AILectureRecording.course_id == batch.course_id, AILectureRecording.deleted_at.is_(None),
    ).first()
    if not item:
        raise HTTPException(404, "Recording is not available")
    return item


@router.post("/batches/{batch_id}/classes/{session_id}/playback")
def authorize_recording_playback(batch_id: int, session_id: int, response: Response,
                                 db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = _batch(db, user, batch_id)
    item = _batch_recording(db, batch, session_id)
    if not item.learner_visible or not _recording_available(item):
        raise HTTPException(404, "Recording is not available")
    response.headers["Cache-Control"] = "no-store"
    return {"ticket": create_access_token({
        "purpose": "batch_recording_playback", "uid": user.id, "batch_id": batch.id,
        "recording_id": item.id, "media_version": hashlib.sha256(item.storage_key.encode()).hexdigest(),
        "session_version": int(user.session_version or 0),
    }, PLAYBACK_TTL)}


@router.patch("/batches/{batch_id}/classes/{session_id}/recording-visibility")
def update_recording_visibility(batch_id: int, session_id: int, visible: bool,
                                db: Session = Depends(get_db),
                                user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True)
    item = _batch_recording(db, batch, session_id)
    item.learner_visible = visible
    db.commit()
    return {"recording_available": visible}


@router.get("/batches/{batch_id}/classes/{session_id}/recording")
def stream_batch_recording(batch_id: int, session_id: int, ticket: str = Query(max_length=2048),
                           range_header: str | None = Header(default=None, alias="Range"),
                           db: Session = Depends(get_db)):
    denied = HTTPException(401, "Recording access expired or is invalid")
    try:
        claims = decode_access_token(ticket)
    except JWTError:
        raise denied from None
    if (claims.get("purpose") != "batch_recording_playback" or claims.get("batch_id") != batch_id
            or type(claims.get("uid")) is not int):
        raise denied
    user = db.get(User, claims["uid"])
    if not user or user.must_change_password or claims.get("session_version") != int(user.session_version or 0):
        raise denied
    ensure_institution_active(user)
    batch = _batch(db, user, batch_id)
    item = _batch_recording(db, batch, session_id)
    if (not item.learner_visible or item.id != claims.get("recording_id")
            or hashlib.sha256(item.storage_key.encode()).hexdigest() != claims.get("media_version")):
        raise denied
    if _is_drive_recording(item):
        try:
            owner = recording_drive_connection(db, item.drive_owner_id, item.institution_id)
            if owner.google_email.casefold() != item.drive_owner_email.casefold():
                raise DriveUploadError("recording_owner_account_changed")
            token = refresh_access_token(db, owner.user_id, connection=owner)["access_token"]
        except (DriveUploadError, ValueError):
            raise HTTPException(404, "The trainer’s Google Drive recording is unavailable") from None
        file_id, content_type = item.drive_file_id, item.content_type
        db.close()
        return stream_drive_recording(file_id, token, content_type, range_header)
    if os.getenv("VERCEL"):
        raise HTTPException(404, "Recording file is not available")
    try:
        path = recording_path(recording_root(), item.storage_key)
        if not path.is_file():
            raise HTTPException(404, "Recording file is not available")
    except (OSError, ValueError):
        raise HTTPException(404, "Recording file is not available") from None
    db.close()
    return stream_private_recording(path, range_header)


@router.post("/lessons/{lesson_id}/complete", status_code=201)
def complete_lesson(lesson_id: int, db: Session = Depends(get_db),
                    user: User = Depends(require_roles(UserRole.student))):
    lesson = db.query(TrainingLesson).join(TrainingModule).filter(
        TrainingLesson.id == lesson_id, TrainingModule.published.is_(True)).first()
    if not lesson:
        raise HTTPException(404, "Published lesson not found")
    _batch(db, user, lesson.module.batch_id)
    existing = db.query(TrainingLessonCompletion).filter_by(lesson_id=lesson.id, student_id=user.id).first()
    if existing: return {"status": "already_completed", "completed_at": existing.completed_at}
    row = TrainingLessonCompletion(lesson_id=lesson.id, student_id=user.id)
    db.add(row); db.commit(); db.refresh(row)
    return {"status": "completed", "completed_at": row.completed_at}


def _progress(db: Session, batch: TrainingBatch, student: User) -> dict:
    lesson_ids = [value for (value,) in db.query(TrainingLesson.id).join(TrainingModule).filter(
        TrainingModule.batch_id == batch.id, TrainingModule.published.is_(True), TrainingLesson.required.is_(True)).all()]
    lessons_done = db.query(func.count(TrainingLessonCompletion.id)).filter(
        TrainingLessonCompletion.student_id == student.id,
        TrainingLessonCompletion.lesson_id.in_(lesson_ids)).scalar() if lesson_ids else 0
    assignment_ids = [value for (value,) in db.query(Assignment.id).filter(Assignment.course_id == batch.course_id).all()]
    assignments_done = db.query(func.count(Submission.id)).filter(
        Submission.student_id == student.id, Submission.assignment_id.in_(assignment_ids)).scalar() if assignment_ids else 0
    quiz_ids = [value for (value,) in db.query(Quiz.id).filter(Quiz.course_id == batch.course_id).all()]
    quizzes_done = db.query(func.count(func.distinct(QuizAttempt.quiz_id))).filter(
        QuizAttempt.student_id == student.id, QuizAttempt.quiz_id.in_(quiz_ids)).scalar() if quiz_ids else 0
    session_ids = [value for (value,) in db.query(ClassSession.id).join(
        TrainingBatchEnrollment, and_(TrainingBatchEnrollment.batch_id == batch.id,
                                      TrainingBatchEnrollment.student_id == student.id),
    ).filter(ClassSession.training_batch_id == batch.id, ClassSession.course_id == batch.course_id,
             ClassSession.ended_at.is_not(None), ClassSession.tracks_attendance.is_(True),
             ClassSession.scheduled_at >= TrainingBatchEnrollment.enrolled_at).all()]
    attended = db.query(func.count(func.distinct(Attendance.session_id))).filter(
        Attendance.student_id == student.id, Attendance.session_id.in_(session_ids), Attendance.present.is_(True)).scalar() if session_ids else 0
    rates = {
        "lessons": round(100 * lessons_done / len(lesson_ids)) if lesson_ids else None,
        "assignments": round(100 * assignments_done / len(assignment_ids)) if assignment_ids else None,
        "quizzes": round(100 * quizzes_done / len(quiz_ids)) if quiz_ids else None,
        "attendance": round(100 * attended / len(session_ids)) if session_ids else None,
    }
    weights = {"lessons": 40, "assignments": 25, "quizzes": 20, "attendance": 15}
    available = [(rates[key], weight) for key, weight in weights.items() if rates[key] is not None]
    overall = round(sum(value * weight for value, weight in available) / sum(weight for _, weight in available)) if available else 0
    attendance_ok = (batch.certificate_min_attendance <= 0 if rates["attendance"] is None
                     else rates["attendance"] >= batch.certificate_min_attendance)
    eligible = bool(batch.certificate_enabled and batch.status == "completed" and
                    overall >= batch.certificate_min_progress and attendance_ok)
    return {"student_id": student.id, "student_name": student.name, "institutional_id": student.institutional_id,
            "lesson_completed": lessons_done, "lesson_total": len(lesson_ids),
            "assignment_completed": assignments_done, "assignment_total": len(assignment_ids),
            "quiz_completed": quizzes_done, "quiz_total": len(quiz_ids),
            "sessions_attended": attended, "session_total": len(session_ids),
            "rates": rates, "overall_percent": overall, "certificate_eligible": eligible}


@router.get("/batches/{batch_id}/progress")
def batch_progress(batch_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = _batch(db, user, batch_id)
    if user.role == UserRole.student:
        return {"batch": _batch_data(db, batch), "learners": [_progress(db, batch, user)]}
    students = db.query(User).join(TrainingBatchEnrollment, TrainingBatchEnrollment.student_id == User.id).filter(
        TrainingBatchEnrollment.batch_id == batch.id,
        TrainingBatchEnrollment.status.in_(["active", "completed"])).order_by(User.name).all()
    return {"batch": _batch_data(db, batch), "learners": [_progress(db, batch, student) for student in students]}


def _certificate_data(row: TrainingCertificate) -> dict:
    return {"id": row.id, "batch_id": row.batch_id, "student_id": row.student_id,
            "certificate_number": row.certificate_number, "issued_at": row.issued_at,
            "eligibility_snapshot": row.eligibility_snapshot, "revoked_at": row.revoked_at,
            "learner_name": row.student.name, "batch_name": row.batch.name,
            "course_name": row.batch.course.name, "institution_name": row.batch.institution.name}


@router.get("/batches/{batch_id}/certificates", response_model=list[CertificateOut])
def list_certificates(batch_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    batch = _batch(db, user, batch_id)
    query = db.query(TrainingCertificate).options(
        joinedload(TrainingCertificate.student), joinedload(TrainingCertificate.batch).joinedload(TrainingBatch.course),
        joinedload(TrainingCertificate.batch).joinedload(TrainingBatch.institution)).filter(
            TrainingCertificate.batch_id == batch.id)
    if user.role == UserRole.student: query = query.filter(TrainingCertificate.student_id == user.id)
    return [_certificate_data(row) for row in query.order_by(TrainingCertificate.issued_at.desc()).all()]


@router.post("/batches/{batch_id}/certificates/{student_id}", response_model=CertificateOut, status_code=201)
def issue_certificate(batch_id: int, student_id: int, db: Session = Depends(get_db),
                      user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batch = _batch(db, user, batch_id, manage=True)
    membership = db.query(TrainingBatchEnrollment).filter(
        TrainingBatchEnrollment.batch_id == batch.id, TrainingBatchEnrollment.student_id == student_id,
        TrainingBatchEnrollment.status.in_(["active", "completed"])).first()
    student = db.get(User, student_id)
    if not membership or not student: raise HTTPException(404, "Learner is not enrolled in this batch")
    progress = _progress(db, batch, student)
    if not progress["certificate_eligible"]:
        raise HTTPException(409, "Learner has not met the certificate requirements")
    existing = db.query(TrainingCertificate).filter_by(batch_id=batch.id, student_id=student.id).first()
    if existing and not existing.revoked_at: return _certificate_data(existing)
    if existing:
        existing.revoked_at = None; existing.issued_at = datetime.now(timezone.utc)
        existing.issued_by = user.id; existing.eligibility_snapshot = progress; row = existing
    else:
        row = TrainingCertificate(batch_id=batch.id, student_id=student.id, issued_by=user.id,
                                  certificate_number=f"EKT-{batch.id:05d}-{student.id:06d}-{secrets.token_hex(3).upper()}",
                                  eligibility_snapshot=progress)
        db.add(row)
    membership.status = "completed"; membership.completed_at = membership.completed_at or datetime.now(timezone.utc)
    db.commit(); db.refresh(row)
    return _certificate_data(row)


@router.get("/analytics")
def training_analytics(db: Session = Depends(get_db),
                       user: User = Depends(require_roles(UserRole.admin, UserRole.faculty))):
    batches = _batch_query(db, user).all()
    batch_rows, learner_ids, progress_values, attendance_values, eligible = [], set(), [], [], 0
    total_memberships = completed_memberships = 0
    for batch in batches:
        memberships = db.query(TrainingBatchEnrollment).options(joinedload(TrainingBatchEnrollment.student)).filter(
            TrainingBatchEnrollment.batch_id == batch.id,
            TrainingBatchEnrollment.status.in_(["active", "completed"])).all()
        rows = [_progress(db, batch, membership.student) for membership in memberships]
        learner_ids.update(membership.student_id for membership in memberships)
        progress_values.extend(row["overall_percent"] for row in rows)
        attendance_values.extend(row["rates"]["attendance"] for row in rows
                                 if row["rates"]["attendance"] is not None)
        total_memberships += len(memberships)
        completed_memberships += sum(1 for membership in memberships if membership.status == "completed")
        eligible += sum(1 for row in rows if row["certificate_eligible"])
        recorded_attendance = [row["rates"]["attendance"] for row in rows
                               if row["rates"]["attendance"] is not None]
        batch_rows.append({**_batch_data(db, batch),
                           "average_progress": round(sum(row["overall_percent"] for row in rows) / len(rows)) if rows else 0,
                           "average_attendance": round(sum(recorded_attendance) / len(recorded_attendance))
                                                 if recorded_attendance else None,
                           "eligible_certificates": sum(1 for row in rows if row["certificate_eligible"])})
    statuses = {status: sum(1 for batch in batches if batch.status == status)
                for status in ("planned", "active", "completed", "archived")}
    capacity = sum(batch.capacity for batch in batches)
    return {"batch_count": len(batches), "statuses": statuses, "unique_learners": len(learner_ids),
            "average_progress": round(sum(progress_values) / len(progress_values)) if progress_values else 0,
            "average_attendance": round(sum(attendance_values) / len(attendance_values)) if attendance_values else None,
            "capacity_utilization": round(100 * total_memberships / capacity) if capacity else 0,
            "completion_percent": round(100 * completed_memberships / total_memberships) if total_memberships else 0,
            "eligible_certificates": eligible, "batches": batch_rows}
