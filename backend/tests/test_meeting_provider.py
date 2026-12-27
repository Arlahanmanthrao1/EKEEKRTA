from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from app.core.security import create_access_token
from app.core.secret_box import encrypt_secret
from app.integrations.meeting_provider import ProviderError, meeting_url
from app.models.google_drive import GoogleDriveConnection
from app.models.meeting_provider import InstitutionMeetingProviderConnection
from app.models.scheduled_class import ScheduledClass
from app.models.training import TrainingBatch
from app.routers import calendar, meeting_provider
import test_training_batches


class MeetingProviderTest(test_training_batches.TrainingBatchTest):
    def setUp(self):
        super().setUp()
        self.client.app.include_router(meeting_provider.router)
        self.client.app.include_router(calendar.router)

    def test_connect_requires_the_initiating_faculty_session(self):
        root = "/integrations/meetings/google_meet"
        origin = "http://127.0.0.1:5173"
        headers = {"Authorization": f"Bearer {create_access_token({'sub': '1'})}", "Origin": origin}
        with patch.object(meeting_provider, "configured", return_value=True), patch.object(
            meeting_provider, "credentials", return_value=("id", "secret", "https://api.example/callback"),
        ), patch.object(meeting_provider, "exchange", return_value={"access_token": "a", "refresh_token": "r"}), patch.object(
            meeting_provider, "account_email", return_value="owner@example.org",
        ):
            start = self.client.post(root + "/connect", headers=headers)
            self.assertEqual(start.status_code, 200, start.text)
            state = parse_qs(urlsplit(start.json()["authorization_url"]).query)["state"][0]
            body = {"state": state, "code": "provider-code"}
            callback = self.client.get(root + "/callback", params=body, follow_redirects=False)
            self.assertEqual(callback.status_code, 303)
            self.assertTrue(callback.headers["location"].startswith(origin + "/admin/integrations#"))
            self.assertEqual(self.request("POST", root + "/complete", user=3, json=body).status_code, 403)
            self.assertEqual(self.request("POST", root + "/complete", user=1, json=body).status_code, 204)
            self.assertEqual(self.request("POST", root + "/complete", user=1, json=body).status_code, 400)
            self.assertEqual(self.request("POST", root + "/connect", user=2).status_code, 403)
            self.assertEqual(self.request("DELETE", root + "/connection", user=2).status_code, 403)
            status = self.request("GET", "/integrations/meetings", user=1).json()
            trainer_status = self.request("GET", "/integrations/meetings", user=2).json()
            self.assertTrue(trainer_status[0]["connected"])
            self.assertIsNone(trainer_status[0]["account_email"])
            self.assertEqual(status[0]["account_email"], "owner@example.org")
            self.assertNotIn("refresh_token", status[0])
            self.assertEqual(self.request("DELETE", root + "/connection", user=1).status_code, 204)
            self.assertIsNone(self.request("GET", "/integrations/meetings", user=2).json()[0]["account_email"])

    def test_external_class_is_visible_only_to_its_batch_and_cannot_start_jitsi(self):
        batch = self.create_batch()
        path = f"/training/batches/{batch['id']}"
        self.assertEqual(self.request("POST", path + "/learners", json={"student_id": 3}).status_code, 201)
        date = datetime.now(timezone.utc) + timedelta(days=2)
        payload = {"course_id": 1, "training_batch_id": batch["id"], "title": "Lab", "starts_at": date.isoformat(), "provider": "zoom"}
        with patch("app.routers.schedule.create_meeting", return_value="https://zoom.us/j/123456789") as create:
            plan = self.request("POST", "/schedule", user=2, json=payload)
            self.assertEqual(plan.status_code, 201, plan.text)
            self.assertEqual(self.request("POST", "/schedule", user=2, json=payload).status_code, 409)
            self.assertEqual(create.call_count, 1)
        plan_id = plan.json()["id"]
        self.assertEqual(self.request("POST", f"/schedule/{plan_id}/start", user=2).status_code, 409)
        roster_view = self.request("GET", path + "/classes", user=3).json()
        self.assertEqual(roster_view["scheduled"][0]["meeting_url"], "https://zoom.us/j/123456789")
        self.assertEqual(self.request("GET", path + "/classes", user=4).status_code, 404)
        range_params = {"start": (date - timedelta(days=1)).isoformat(), "end": (date + timedelta(days=1)).isoformat()}
        self.assertEqual(self.request("GET", "/calendar/events", user=3, params=range_params).json()[0]["provider"], "zoom")
        self.assertEqual(self.request("POST", f"/schedule/{plan_id}/cancel", user=2).status_code, 204)
        self.assertIsNone(self.request("GET", path + "/classes", user=3).json()["scheduled"][0]["meeting_url"])

    def test_same_account_required_and_provider_recording_configuration(self):
        batch = self.create_batch()
        self.db.get(TrainingBatch, batch["id"]).recording_drive_folder_id = "Folder_1234567890"
        self.db.add(GoogleDriveConnection(institution_id=1, user_id=2, google_email="trainer@example.org",
                                         encrypted_refresh_token="not-used", scopes="drive.file"))
        for provider in ("google_meet", "zoom"):
            self.db.add(InstitutionMeetingProviderConnection(
                institution_id=1, provider=provider, account_email="wrong@example.org",
                encrypted_refresh_token=encrypt_secret("refresh")))
        self.db.commit()
        meeting_config = {"artifactConfig": {"recordingConfig": {"autoRecordingGeneration": "ON"}}}
        cases = (
            ("google_meet", {"meetingUri": "https://meet.google.com/abc-defg-hij", "config": meeting_config}),
            ("zoom", {"join_url": "https://zoom.us/j/123456789", "settings": {"auto_recording": "cloud"}}),
        )
        for day, (provider, response_data) in enumerate(cases, 1):
            with self.subTest(provider=provider):
                payload = {"course_id": 1, "training_batch_id": batch["id"], "title": "Recording test",
                           "starts_at": (datetime.now(timezone.utc) + timedelta(days=day)).isoformat(),
                           "provider": provider, "record_to_drive": True}
                target = "app.integrations.meeting_provider."
                with patch(target + "configured", return_value=True), patch(
                    target + "exchange", return_value={"access_token": "access"},
                ) as exchange, patch(target + "request_json", return_value=response_data) as request:
                    self.assertEqual(self.request("POST", "/schedule", user=2, json=payload).status_code, 409)
                    exchange.assert_not_called()
                    self.db.query(InstitutionMeetingProviderConnection).filter_by(
                        institution_id=1, provider=provider).update({"account_email": "TRAINER@example.org"})
                    self.db.commit()
                    result = self.request("POST", "/schedule", user=2, json=payload)
                    self.assertEqual(result.status_code, 201, result.text)
                    self.assertTrue(result.json()["record_to_drive"])
                    config = request.call_args.kwargs["json"]
                    if provider == "google_meet":
                        self.assertEqual(config["config"], meeting_config)
                    else:
                        self.assertEqual(config["settings"]["auto_recording"], "cloud")

    def test_external_drive_recording_appears_in_library_without_attendance_penalty(self):
        batch = self.create_batch()
        path = f"/training/batches/{batch['id']}"
        self.assertEqual(self.request("POST", path + "/learners", json={"student_id": 3}).status_code, 201)
        self.db.add(GoogleDriveConnection(institution_id=1, user_id=2, google_email="trainer@example.org",
                                         encrypted_refresh_token="not-used", scopes="drive.file"))
        plan = ScheduledClass(course_id=1, training_batch_id=batch["id"], title="External lecture",
                              starts_at=datetime.now(timezone.utc) - timedelta(minutes=5), provider="zoom",
                              meeting_url="https://zoom.us/j/123456789", record_to_drive=True)
        self.db.add(plan)
        self.db.commit()
        file = {"id": "DriveRecording_123", "name": "lecture.mp4", "mimeType": "video/mp4", "size": 20}
        payload = {"file_id": file["id"], "permissions_confirmed": True}
        with patch("app.routers.training.validate_recording_file", return_value=file):
            response = self.request("PUT", f"{path}/scheduled-classes/{plan.id}/drive-recording", user=2, json=payload)
            self.assertEqual(response.status_code, 200, response.text)
        roster = self.request("GET", path + "/classes", user=3).json()
        self.assertEqual(roster["scheduled"][0]["status"], "ended")
        self.assertIsNone(roster["scheduled"][0]["meeting_url"])
        library = self.request("GET", "/training/recordings", user=3).json()
        self.assertEqual(library["recordings"][0]["title"], "External lecture")
        progress = self.request("GET", path + "/progress", user=3).json()["learners"][0]
        self.assertEqual(progress["session_total"], 0)

    def test_zoom_host_links_and_untrusted_domains_are_rejected(self):
        for link in ("https://zoom.us/s/123?zak=token", "https://zoom.us/j/123?zak=token", "https://zoom.us.example.org/j/123", "https://zoom.us@other.org/j/123"):
            with self.subTest(link=link), self.assertRaises(ProviderError):
                meeting_url("zoom", link)

    def test_provider_requests_save_only_the_participant_urls(self):
        batch = self.create_batch()
        for index, (provider, provider_result, join, endpoint) in enumerate((
            ("google_meet", {"meetingUri": "https://meet.google.com/abc-defg-hij"},
             "https://meet.google.com/abc-defg-hij", "https://meet.googleapis.com/v2/spaces"),
            ("zoom", {"join_url": "https://zoom.us/j/123?pwd=example", "start_url": "https://zoom.us/s/123?zak=secret"},
             "https://zoom.us/j/123?pwd=example", "https://api.zoom.us/v2/users/me/meetings"),
        )):
            with self.subTest(provider=provider):
                self.db.add(InstitutionMeetingProviderConnection(institution_id=1, provider=provider,
                                                      account_email="test@example.org",
                                                      encrypted_refresh_token=encrypt_secret("old-token")))
                self.db.commit()
                target = "app.integrations.meeting_provider."
                with patch(target + "configured", return_value=True), patch(
                    target + "exchange", return_value={"access_token": "access", "refresh_token": "rotated"},
                ), patch(target + "request_json", return_value=provider_result) as api:
                    response = self.request("POST", "/schedule", user=2, json={
                        "course_id": 1, "training_batch_id": batch["id"], "title": "Lab",
                        "starts_at": (datetime.now(timezone.utc) + timedelta(days=2 + index)).isoformat(),
                        "provider": provider, "duration_minutes": 45,
                    })
                self.assertEqual(response.status_code, 201, response.text)
                self.assertEqual(response.json()["meeting_url"], join)
                self.assertNotIn("start_url", response.json())
                self.assertEqual(api.call_args.args, ("POST", endpoint))
                if provider == "zoom":
                    self.assertEqual(api.call_args.kwargs["json"]["duration"], 45)
