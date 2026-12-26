from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

from app.core.security import create_access_token
from app.core.secret_box import encrypt_secret
from app.integrations.meeting_provider import ProviderError, meeting_url
from app.models.meeting_provider import InstitutionMeetingProviderConnection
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
