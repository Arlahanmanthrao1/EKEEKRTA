from typing import Literal
from urllib.parse import parse_qsl, urlsplit

import httpx
from fastapi import HTTPException

from app.config import settings
from app.core.secret_box import decrypt_secret, encrypt_secret
from app.integrations.google_drive import DriveUploadError, recording_drive_connection
from app.models.institution import InstitutionType
from app.models.meeting_provider import InstitutionMeetingProviderConnection, MeetingProviderConnection

Provider = Literal["google_meet", "zoom"]
GOOGLE_SCOPE = "https://www.googleapis.com/auth/meetings.space.created"
GOOGLE_RECORDING_SCOPE = "https://www.googleapis.com/auth/meetings.space.settings"


def credentials(provider: Provider):
    if provider == "google_meet":
        return (settings.meeting_google_client_id.strip(), settings.meeting_google_client_secret.get_secret_value(),
                settings.meeting_google_redirect_uri.strip())
    return (settings.meeting_zoom_client_id.strip(), settings.meeting_zoom_client_secret.get_secret_value(),
            settings.meeting_zoom_redirect_uri.strip())


def configured(provider: Provider) -> bool:
    return all(credentials(provider))


def institution_manages_meetings(user):
    return user.institution.institution_type == InstitutionType.training_institution.value


def connection_query(db, user, provider):
    if institution_manages_meetings(user):
        return db.query(InstitutionMeetingProviderConnection).filter_by(
            institution_id=user.institution_id, provider=provider)
    return db.query(MeetingProviderConnection).filter_by(
        user_id=user.id, institution_id=user.institution_id, provider=provider)


class ProviderError(Exception):
    pass


def request_json(method, url, **options):
    try:
        response = httpx.request(method, url, timeout=10, **options)
        response.raise_for_status()
        result = response.json()
        if isinstance(result, dict):
            return result
    except (httpx.HTTPError, ValueError):
        pass
    raise ProviderError("The meeting provider could not complete the request")


def exchange(provider, **fields):
    client_id, secret, _ = credentials(provider)
    if provider == "google_meet":
        return request_json("POST", "https://oauth2.googleapis.com/token",
                            data={**fields, "client_id": client_id, "client_secret": secret})
    return request_json("POST", "https://zoom.us/oauth/token", data=fields, auth=(client_id, secret))


def account_email(provider, token):
    url = ("https://openidconnect.googleapis.com/v1/userinfo" if provider == "google_meet"
           else "https://api.zoom.us/v2/users/me")
    profile = request_json("GET", url, headers={"Authorization": f"Bearer {token}"})
    email = profile.get("email")
    if not isinstance(email, str) or not email or len(email) > 254:
        raise ProviderError("The provider did not give Ekeekrta an account email")
    if provider == "google_meet" and profile.get("email_verified") is not True:
        raise ProviderError("The Google account email is not verified")
    return email


def meeting_url(provider, value):
    if not isinstance(value, str) or len(value) > 2048:
        raise ProviderError("The provider did not return a meeting link")
    try:
        parsed = urlsplit(value)
        host = parsed.hostname or ""
        known_host = (host == "meet.google.com" if provider == "google_meet"
                      else host == "zoom.us" or host.endswith(".zoom.us"))
        # Only participant URLs. Zoom's /s/ start URL may contain a host credential.
        if (parsed.scheme == "https" and known_host and parsed.netloc == host
                and not parsed.fragment
                and not any(key.lower() in {"zak", "access_token", "token"} for key, _ in parse_qsl(parsed.query))
                and (provider == "google_meet" or parsed.path.startswith("/j/"))
                and not any(char.isspace() or char == "\\" for char in value)):
            return value
    except ValueError:
        pass
    raise ProviderError("The provider returned an invalid participant link")


def create_meeting(db, user, provider, title, starts_at, duration_minutes, *, record_to_drive=False):
    if not configured(provider):
        raise HTTPException(503, "This meeting provider is not configured")
    connection = connection_query(db, user, provider).with_for_update().first()
    if connection is None:
        detail = ("Ask your training institution administrator to connect this provider in Integrations"
                  if institution_manages_meetings(user) else "Connect your meeting account in Integrations before scheduling")
        raise HTTPException(409, detail)
    if record_to_drive:
        try:
            drive = recording_drive_connection(db, user.id, user.institution_id)
        except DriveUploadError:
            raise HTTPException(409, "Connect your Google Drive from Trainer Integrations before scheduling a recording") from None
        if drive.google_email.casefold() != connection.account_email.casefold():
            raise HTTPException(409, "The meeting account email must match your connected Google Drive email. Ask your training administrator to check the connection.")
    try:
        tokens = exchange(provider, grant_type="refresh_token",
                          refresh_token=decrypt_secret(connection.encrypted_refresh_token))
        access = tokens.get("access_token")
        if not access:
            raise ProviderError("The meeting provider did not issue an access token")
    except (ProviderError, ValueError):
        raise HTTPException(502, "Could not authorize the meeting provider. Retry or reconnect in Integrations.") from None

    # Keep rotated Zoom refresh tokens even when meeting creation subsequently fails.
    if tokens.get("refresh_token"):
        connection.encrypted_refresh_token = encrypt_secret(tokens["refresh_token"])
        db.flush()
    headers = {"Authorization": f"Bearer {access}"}
    try:
        if provider == "google_meet":
            # This generates a meeting space; schedule and roster visibility live in the LMS.
            config = {"config": {"artifactConfig": {"recordingConfig": {
                "autoRecordingGeneration": "ON",
            }}}} if record_to_drive else {}
            data = request_json("POST", "https://meet.googleapis.com/v2/spaces", headers=headers, json=config)
            if record_to_drive and data.get("config", {}).get("artifactConfig", {}).get(
                    "recordingConfig", {}).get("autoRecordingGeneration") != "ON":
                db.commit()
                raise HTTPException(409, "Google Meet did not enable automatic recording. Check the organizer’s Workspace plan and recording permissions.")
            return meeting_url(provider, data.get("meetingUri"))
        zoom_settings = {"join_before_host": False, "waiting_room": True, "mute_upon_entry": True}
        if record_to_drive:
            zoom_settings["auto_recording"] = "cloud"
        data = request_json("POST", "https://api.zoom.us/v2/users/me/meetings", headers=headers, json={
            "topic": title, "type": 2, "start_time": starts_at.isoformat(), "duration": duration_minutes,
            "settings": zoom_settings,
        })
        if record_to_drive and data.get("settings", {}).get("auto_recording") != "cloud":
            db.commit()
            raise HTTPException(409, "Zoom did not enable automatic cloud recording. Check the host’s Zoom plan and cloud recording settings.")
        return meeting_url(provider, data.get("join_url"))
    except ProviderError:
        db.commit()
        if record_to_drive:
            detail = ("Google Meet could not schedule recording. Reconnect the organizer’s account and check Workspace recording permissions."
                      if provider == "google_meet" else "Zoom could not schedule cloud recording. Check the host’s license and recording settings.")
            raise HTTPException(502, detail) from None
        raise HTTPException(502, "The provider did not return a usable meeting link. Check your provider account before retrying.") from None
