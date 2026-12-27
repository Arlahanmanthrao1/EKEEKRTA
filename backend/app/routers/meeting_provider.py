import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import delete
from sqlalchemy.orm import Session

from pydantic import BaseModel, Field

from app.config import settings
from app.core.deps import require_roles
from app.core.institution_domains import configured_login_origins
from app.core.secret_box import decrypt_secret, encrypt_secret
from app.database import get_db
from app.integrations.meeting_provider import (GOOGLE_RECORDING_SCOPE, GOOGLE_SCOPE,
                                               Provider, ProviderError, account_email,
                                               configured, connection_query, credentials, exchange,
                                               institution_manages_meetings)
from app.models.google_drive import GoogleDriveConnection
from app.models.institution import Institution
from app.models.meeting_provider import (InstitutionMeetingProviderConnection, MeetingOAuthState,
                                         MeetingProviderConnection)
from app.models.user import User, UserRole

router = APIRouter(prefix="/integrations/meetings", tags=["meeting integrations"])
meeting_staff = require_roles(UserRole.faculty, UserRole.admin)


def can_manage(user):
    role = UserRole.admin if institution_manages_meetings(user) else UserRole.faculty
    return user.role == role


def require_manager(user=Depends(meeting_staff)):
    if not can_manage(user):
        raise HTTPException(403, "You cannot manage meeting provider connections")
    return user


def lock_connection_owner(db, user):
    if institution_manages_meetings(user):
        db.query(Institution.id).filter_by(id=user.institution_id).with_for_update().one()
    else:
        db.query(User.id).filter_by(id=user.id).with_for_update().one()


@router.get("")
def providers(response: Response, db: Session = Depends(get_db), user=Depends(meeting_staff)):
    response.headers["Cache-Control"] = "no-store"
    drive = None
    if institution_manages_meetings(user) and user.role == UserRole.faculty:
        drive = db.query(GoogleDriveConnection).filter_by(
            user_id=user.id, institution_id=user.institution_id, revoked_at=None).first()
    return [
        {"provider": provider, "configured": configured(provider),
         "connected": bool(connection),
         "account_email": connection.account_email if connection and can_manage(user) else None,
         "drive_connected": bool(drive),
         "drive_email_matches": bool(drive and connection and
                                     drive.google_email.casefold() == connection.account_email.casefold())}
        for provider in ("google_meet", "zoom")
        for connection in [connection_query(db, user, provider).first()]
    ]


@router.post("/{provider}/connect")
def connect(provider: Provider, request: Request, db: Session = Depends(get_db), user=Depends(require_manager)):
    if not configured(provider):
        raise HTTPException(503, "This meeting provider is not configured by the Ekeekrta operator")
    origin = request.headers.get("origin")
    allowed = [value.strip().rstrip("/") for value in settings.allowed_origins.split(",")]
    if not origin or origin not in allowed + configured_login_origins():
        raise HTTPException(403, "Open Integrations from your Ekeekrta portal")

    now = datetime.now(timezone.utc)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    db.query(MeetingOAuthState).filter(MeetingOAuthState.expires_at <= now).delete(synchronize_session=False)
    db.add(MeetingOAuthState(state_hash=hashlib.sha256(state.encode()).hexdigest(), provider=provider,
                            user_id=user.id, institution_id=user.institution_id,
                            encrypted_verifier=encrypt_secret(verifier), return_url=f"{origin}/{user.role.value}/integrations",
                            expires_at=now + timedelta(minutes=10), session_version=user.session_version or 0))
    db.commit()
    client_id, _, redirect_uri = credentials(provider)
    params = {"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "state": state}
    authorize_url = "https://zoom.us/oauth/authorize"
    if provider == "google_meet":
        authorize_url = "https://accounts.google.com/o/oauth2/v2/auth"
        scopes = f"openid email {GOOGLE_SCOPE}"
        if institution_manages_meetings(user):
            scopes += f" {GOOGLE_RECORDING_SCOPE}"
        params.update(scope=scopes, access_type="offline", prompt="consent",
                      code_challenge=challenge, code_challenge_method="S256")
    # Zoom General Apps take scopes from the Marketplace app configuration.
    return {"authorization_url": f"{authorize_url}?{urlencode(params)}"}


@router.get("/{provider}/callback", include_in_schema=False)
def callback(provider: Provider, state: str = Query(min_length=32, max_length=128),
             code: str | None = Query(default=None, max_length=4096), db: Session = Depends(get_db)):
    item = db.get(MeetingOAuthState, hashlib.sha256(state.encode()).hexdigest())
    if not item or item.provider != provider:
        raise HTTPException(400, "This connection request has expired. Return to Integrations and try again.")
    fragment = urlencode({"provider": provider, "state": state, "code": code or ""})
    return RedirectResponse(f"{item.return_url}#{fragment}", status_code=303,
                            headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"})


class ConnectionResult(BaseModel):
    state: str = Field(min_length=32, max_length=128)
    code: str = Field(max_length=4096)


@router.post("/{provider}/complete", status_code=204)
def complete(provider: Provider, result: ConnectionResult, db: Session = Depends(get_db), user=Depends(require_manager)):
    now = datetime.now(timezone.utc)
    lock_connection_owner(db, user)
    consumed = db.execute(delete(MeetingOAuthState).where(
        MeetingOAuthState.state_hash == hashlib.sha256(result.state.encode()).hexdigest(),
        MeetingOAuthState.provider == provider, MeetingOAuthState.expires_at > now,
        MeetingOAuthState.user_id == user.id, MeetingOAuthState.institution_id == user.institution_id,
        MeetingOAuthState.session_version == (user.session_version or 0),
    ).returning(MeetingOAuthState)).scalar_one_or_none()
    if not consumed:
        raise HTTPException(400, "Start the connection again from your signed-in account")
    verifier = consumed.encrypted_verifier
    try:
        if not result.code or not configured(provider):
            raise ProviderError("Connection declined or unavailable")
        pkce = {"code_verifier": decrypt_secret(verifier)} if provider == "google_meet" else {}
        tokens = exchange(provider, grant_type="authorization_code", code=result.code,
                          redirect_uri=credentials(provider)[2], **pkce)
        refresh, access = tokens.get("refresh_token"), tokens.get("access_token")
        if not refresh or not access:
            raise ProviderError("Offline permission was not granted")
        email = account_email(provider, access)
    except (ProviderError, ValueError):
        db.commit()
        raise HTTPException(502, "Could not connect your account. Start again from Integrations.") from None
    connection = connection_query(db, user, provider).with_for_update().first()
    if connection is None:
        if institution_manages_meetings(user):
            connection = InstitutionMeetingProviderConnection(institution_id=user.institution_id, provider=provider)
        else:
            connection = MeetingProviderConnection(user_id=user.id, institution_id=user.institution_id, provider=provider)
        db.add(connection)
    connection.account_email = email
    connection.encrypted_refresh_token = encrypt_secret(refresh)
    db.commit()


@router.delete("/{provider}/connection", status_code=204)
def disconnect(provider: Provider, db: Session = Depends(get_db), user=Depends(require_manager)):
    lock_connection_owner(db, user)
    connection_query(db, user, provider).delete(synchronize_session=False)
    states = db.query(MeetingOAuthState).filter_by(institution_id=user.institution_id, provider=provider)
    if not institution_manages_meetings(user):
        states = states.filter_by(user_id=user.id)
    states.delete(synchronize_session=False)
    db.commit()
