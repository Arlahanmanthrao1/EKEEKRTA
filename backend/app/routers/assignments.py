from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy.orm import Session
from datetime import datetime, timezone
from io import BytesIO
from pathlib import PurePosixPath
from urllib.parse import quote
from zipfile import BadZipFile, ZipFile

from app.database import get_db
from app.models.assignment import Assignment, Submission, SubmissionFile
from app.models.user import User, UserRole
from app.schemas.assignment import AssignmentCreate, AssignmentDetails, AssignmentOut, SubmissionCreate, SubmissionGrade, SubmissionOut, as_utc
from app.core.deps import get_current_user, require_roles

from app.core.access import course_access, resource_access, tenant
from app.models.course import Course, Enrollment
import math

router = APIRouter(prefix="/assignments", tags=["assignments"])
MAX_UPLOAD_BYTES = 3 * 1024 * 1024
FILE_SIGNATURES = {".pdf": b"%PDF-", ".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}

def check_submission(assignment: Assignment, mode: str) -> None:
    if assignment.submission_mode not in ("either", mode):
        message = "Upload a file for this assignment" if assignment.submission_mode == "file" else "Submit a hosted link for this assignment"
        raise HTTPException(422, message)
    if not assignment.allow_late and assignment.due_date and datetime.now(timezone.utc) > as_utc(assignment.due_date):
        raise HTTPException(409, "Submissions closed at the assignment deadline")


def validate_upload(name: str, content: bytes) -> str:
    name = PurePosixPath(name.replace("\\", "/")).name.strip()
    if not name or len(name) > 255 or not name.isprintable():
        raise HTTPException(422, "Choose a file with a valid name (up to 255 characters).")
    if not content:
        raise HTTPException(422, "The file is empty.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Assignment files must be 3 MiB or smaller.")

    extension = PurePosixPath(name).suffix.lower()
    if extension in FILE_SIGNATURES and content.startswith(FILE_SIGNATURES[extension]):
        return name
    if extension == ".docx":
        try:
            with ZipFile(BytesIO(content)) as package:
                if {"[Content_Types].xml", "word/document.xml"}.issubset(package.namelist()):
                    return name
        except BadZipFile:
            pass
    raise HTTPException(415, "Upload a valid PDF, Word (.docx), PNG, or JPEG file.")


@router.post("/", response_model=AssignmentOut, status_code=201)
def create_assignment(
    assignment_in: AssignmentCreate,
    db: Session = Depends(get_db),
    _=Depends(require_roles(UserRole.faculty, UserRole.admin)),
):
    course_access(db, _, assignment_in.course_id, manage=True)
    assignment = Assignment(**assignment_in.model_dump())
    db.add(assignment)
    db.commit()
    db.refresh(assignment)
    return assignment


@router.patch("/{assignment_id}", response_model=AssignmentOut)
def update_assignment(
    assignment_id: int,
    changes: AssignmentDetails,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.faculty, UserRole.admin)),
):
    assignment = resource_access(db, current_user, Assignment, assignment_id, manage=True)
    db.refresh(assignment, with_for_update=True)
    if changes.max_marks != assignment.max_marks and db.query(Submission.id).filter(
        Submission.assignment_id == assignment_id, Submission.marks_obtained.is_not(None),
    ).first():
        raise HTTPException(409, "Maximum marks cannot change after a submission has been graded")
    fields = changes.model_dump()
    # Older assignment editors do not send the new submission settings.
    for key in ("submission_mode", "allow_late", "resource_url"):
        if key not in changes.model_fields_set:
            fields.pop(key)
    if changes.due_date is None and not fields.get("allow_late", assignment.allow_late):
        raise HTTPException(422, "Set a deadline before closing late submissions")
    for field, value in fields.items():
        setattr(assignment, field, value)
    db.commit()
    db.refresh(assignment)
    return assignment


@router.get("/course/{course_id}", response_model=list[AssignmentOut])
def list_assignments(course_id: int, db: Session = Depends(get_db), _=Depends(get_current_user)):
    course_access(db, _, course_id)
    return db.query(Assignment).filter(Assignment.course_id == course_id).order_by(Assignment.id.desc()).all()


@router.get("/submissions/me", response_model=list[SubmissionOut])
def list_my_submissions(
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.student)),
):
    """Powers the student dashboard's assignment status list."""
    return db.query(Submission).join(Assignment).join(Course).filter(Submission.student_id == current_user.id, Course.institution_id == tenant(current_user)).all()


@router.get("/{assignment_id}/submissions", response_model=list[SubmissionOut])
def list_submissions_for_assignment(
    assignment_id: int,
    db: Session = Depends(get_db),
    _=Depends(require_roles(UserRole.faculty, UserRole.admin)),
):
    """Powers the faculty grading view - every student's submission for
    one assignment."""
    resource_access(db, _, Assignment, assignment_id, manage=True)
    query = db.query(Submission).join(User, User.id == Submission.student_id).filter(Submission.assignment_id == assignment_id, User.institution_id == tenant(_))
    if _.role == UserRole.faculty:
        course_id = db.get(Assignment, assignment_id).course_id
        query = query.filter(Submission.student_id.in_(db.query(Enrollment.student_id).filter(Enrollment.course_id == course_id)))
    return [
        SubmissionOut.model_validate(row).model_copy(update={"student_name": row.student.name})
        for row in query.order_by(Submission.id.desc()).all()
    ]


@router.post("/submit", response_model=SubmissionOut, status_code=201)
def submit_assignment(
    submission_in: SubmissionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.student)),
):
    assignment = resource_access(db, current_user, Assignment, submission_in.assignment_id)
    check_submission(assignment, "link")
    submission = Submission(
        assignment_id=submission_in.assignment_id,
        student_id=current_user.id,
        file_url=submission_in.file_url,
    )
    db.add(submission)
    db.commit()
    db.refresh(submission)
    return submission


@router.post("/{assignment_id}/upload", response_model=SubmissionOut, status_code=201)
def upload_assignment(
    assignment_id: int,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.student)),
):
    assignment = resource_access(db, current_user, Assignment, assignment_id)
    check_submission(assignment, "file")
    try:
        content = file.file.read(MAX_UPLOAD_BYTES + 1)
    finally:
        file.file.close()
    name = validate_upload(file.filename or "", content)
    submission = Submission(
        assignment_id=assignment_id, student_id=current_user.id,
        file_name=name, file_size=len(content),
    )
    db.add(submission)
    db.flush()
    db.add(SubmissionFile(submission_id=submission.id, content=content))
    db.commit()
    db.refresh(submission)
    return submission


@router.get("/submissions/{submission_id}/file")
def download_submission_file(
    submission_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles(UserRole.student, UserRole.faculty, UserRole.admin)),
):
    submission = db.get(Submission, submission_id)
    if not submission or not submission.file_name:
        raise HTTPException(404, "Submission file not found")
    is_student = current_user.role == UserRole.student
    if is_student and submission.student_id != current_user.id:
        raise HTTPException(404, "Submission file not found")
    assignment = resource_access(db, current_user, Assignment, submission.assignment_id, manage=not is_student)
    student = db.get(User, submission.student_id)
    if not student or student.institution_id != tenant(current_user):
        raise HTTPException(404, "Submission file not found")
    if current_user.role == UserRole.faculty and not db.query(Enrollment).filter(
        Enrollment.course_id == assignment.course_id, Enrollment.student_id == student.id,
    ).first():
        raise HTTPException(403, "Student is no longer enrolled in your course")
    stored = db.get(SubmissionFile, submission_id)
    if not stored:
        raise HTTPException(404, "Submission file not found")
    return Response(stored.content, media_type="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(submission.file_name, safe='')}",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/submissions/{submission_id}/grade", response_model=SubmissionOut)
def grade_submission(
    submission_id: int,
    marks: float | None = None,
    grade: SubmissionGrade | None = None,
    db: Session = Depends(get_db),
    _=Depends(require_roles(UserRole.faculty, UserRole.admin)),
):
    submission = db.query(Submission).filter(Submission.id == submission_id).first()
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found")
    assignment = resource_access(db, _, Assignment, submission.assignment_id, manage=True)
    db.refresh(assignment, with_for_update=True)
    student = db.get(User, submission.student_id)
    if not student or student.institution_id != tenant(_):
        raise HTTPException(404, "Submission not found")
    if _.role == UserRole.faculty and not db.query(Enrollment).filter(Enrollment.course_id == assignment.course_id, Enrollment.student_id == student.id).first():
        raise HTTPException(403, "Student is no longer enrolled in your course")
    value = grade.marks if grade is not None else marks
    if value is None or not math.isfinite(value) or value < 0 or value > assignment.max_marks:
        raise HTTPException(422, "Marks must be between zero and the assignment maximum")
    submission.marks_obtained = value
    if grade is not None:
        submission.feedback = (grade.feedback or "").strip() or None
    db.commit()
    db.refresh(submission)
    return submission
