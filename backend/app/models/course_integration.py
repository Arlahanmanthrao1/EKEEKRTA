from sqlalchemy import Column, ForeignKey, Integer, String

from app.database import Base


class CourseIntegration(Base):
    __tablename__ = "course_integrations"

    id = Column(Integer, primary_key=True)
    course_id = Column(Integer, ForeignKey("courses.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(20), nullable=False)
    title = Column(String(160), nullable=False)
    url = Column(String(2048), nullable=False)
