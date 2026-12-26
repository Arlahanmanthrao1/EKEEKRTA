from datetime import datetime, timezone
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class AssignmentDetails(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    description: str | None = Field(default=None, max_length=10000)
    due_date: datetime | None = None
    max_marks: float = Field(default=100.0, gt=0, allow_inf_nan=False)
    submission_mode: Literal["either", "file", "link"] = "either"
    allow_late: bool = True
    resource_url: str | None = Field(default=None, max_length=2048)

    _normalize_deadline = field_validator("due_date")(as_utc)

    @model_validator(mode="after")
    def check_submission_deadline(self):
        if not self.allow_late and self.due_date is None:
            raise ValueError("Set a deadline before closing late submissions")
        return self

    @field_validator("resource_url")
    @classmethod
    def validate_resource(cls, value):
        if value is None:
            return None
        parts = urlsplit(value.strip())
        if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None:
            raise ValueError("Enter an HTTPS resource link without credentials")
        return value.strip()


class AssignmentCreate(AssignmentDetails):
    course_id: int


class AssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    course_id: int
    title: str
    description: str | None = None
    due_date: datetime | None = None
    max_marks: float
    submission_mode: Literal["either", "file", "link"] = "either"
    allow_late: bool = True
    resource_url: str | None = None

    _normalize_deadline = field_validator("due_date")(as_utc)


class SubmissionCreate(BaseModel):
    assignment_id: int
    file_url: str = Field(max_length=2048)

    @field_validator("file_url")
    @classmethod
    def validate_link(cls, value):
        value = value.strip()
        url = urlsplit(value)
        if url.scheme not in {"http", "https"} or not url.hostname or url.username or url.password:
            raise ValueError("Use an HTTP or HTTPS file link without credentials")
        return value


class SubmissionGrade(BaseModel):
    marks: float = Field(ge=0, allow_inf_nan=False)
    feedback: str | None = Field(default=None, max_length=2000)


class SubmissionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    assignment_id: int
    student_id: int
    file_url: str | None = None
    file_name: str | None = None
    file_size: int | None = None
    marks_obtained: float | None = None
    feedback: str | None = None
    submitted_at: datetime | None = None
    student_name: str | None = None

    _normalize_submitted_at = field_validator("submitted_at")(as_utc)
