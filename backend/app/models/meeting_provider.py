from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from app.database import Base


class MeetingProviderConnection(Base):
    __tablename__ = "meeting_provider_connections"
    __table_args__ = (UniqueConstraint("user_id", "provider"),)

    id = Column(Integer, primary_key=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(16), nullable=False)
    account_email = Column(String(254), nullable=False)
    encrypted_refresh_token = Column(Text, nullable=False)


class InstitutionMeetingProviderConnection(Base):
    __tablename__ = "institution_meeting_provider_connections"

    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), primary_key=True)
    provider = Column(String(16), primary_key=True)
    account_email = Column(String(254), nullable=False)
    encrypted_refresh_token = Column(Text, nullable=False)


class MeetingOAuthState(Base):
    __tablename__ = "meeting_oauth_states"

    state_hash = Column(String(64), primary_key=True)
    institution_id = Column(Integer, ForeignKey("institutions.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(16), nullable=False)
    encrypted_verifier = Column(Text, nullable=False)
    return_url = Column(String(512), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    session_version = Column(Integer, nullable=False)
