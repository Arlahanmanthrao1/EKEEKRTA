from sqlalchemy import Boolean, Column, Integer, LargeBinary, String, Text, ForeignKey, DateTime, Float, func, true
from sqlalchemy.orm import relationship

from app.database import Base


class Assignment(Base):
    __tablename__ = "assignments"

    id = Column(Integer, primary_key=True, index=True)
    course_id = Column(Integer, ForeignKey("courses.id"), nullable=False)
    title = Column(String, nullable=False)
    description = Column(Text, nullable=True)
    due_date = Column(DateTime(timezone=True), nullable=True)
    max_marks = Column(Float, default=100.0)
    submission_mode = Column(String(12), nullable=False, default="either", server_default="either")
    allow_late = Column(Boolean, nullable=False, default=True, server_default=true())
    resource_url = Column(String(2048), nullable=True)

    course = relationship("Course")
    submissions = relationship("Submission", back_populates="assignment")


class Submission(Base):
    __tablename__ = "submissions"

    id = Column(Integer, primary_key=True, index=True)
    assignment_id = Column(Integer, ForeignKey("assignments.id"), nullable=False)
    student_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    file_url = Column(String, nullable=True)
    file_name = Column(String(255), nullable=True)
    file_size = Column(Integer, nullable=True)
    submitted_at = Column(DateTime(timezone=True), server_default=func.now())
    marks_obtained = Column(Float, nullable=True)
    feedback = Column(Text, nullable=True)

    assignment = relationship("Assignment", back_populates="submissions")
    student = relationship("User")


class SubmissionFile(Base):
    __tablename__ = "submission_files"

    submission_id = Column(Integer, ForeignKey("submissions.id", ondelete="CASCADE"), primary_key=True)
    content = Column(LargeBinary, nullable=False)
