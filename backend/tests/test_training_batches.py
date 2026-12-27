"""Disposable coverage for training batch isolation and delivery workflows."""
import unittest
import os

import httpx
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models
from app.core.security import create_access_token
from app.database import Base, get_db
from app.models.course import Course
from app.models.google_drive import GoogleDriveConnection
from app.models.attendance import Attendance, ClassSession
from app.models.institution import Department, Institution, InstitutionType
from app.models.training import TrainingBatchEnrollment
from app.models.user import User, UserRole
from app.config import settings
from app.routers import assignments, attendance, course_integrations, lectures, schedule, training


class TrainingBatchTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        institution = Institution(id=1, name="Skills Academy", email_domain="skills.example",
                                  institution_type=InstitutionType.training_institution.value)
        university = Institution(id=2, name="University", email_domain="university.example")
        self.db.add_all([institution, university]); self.db.flush()
        self.db.add(Department(institution_id=1, name="Software"))
        self.db.add_all([
            User(id=1, institution_id=1, name="Admin", email="admin@skills.example", role=UserRole.admin, hashed_password="x"),
            User(id=2, institution_id=1, name="Trainer", email="trainer@skills.example", role=UserRole.faculty, department="Software", hashed_password="x"),
            User(id=3, institution_id=1, name="Learner One", email="one@skills.example", role=UserRole.student, department="Software", institutional_id="L001", hashed_password="x"),
            User(id=4, institution_id=1, name="Learner Two", email="two@skills.example", role=UserRole.student, department="Software", institutional_id="L002", hashed_password="x"),
            User(id=5, institution_id=2, name="Other Admin", email="admin@university.example", role=UserRole.admin, hashed_password="x"),
        ]); self.db.flush()
        self.db.add(Course(id=1, institution_id=1, name="Full Stack", code="FS", department="Software", course_type="academic", enrollment_mode="elective"))
        self.db.commit()
        api = FastAPI()
        for module in (training, attendance, schedule, lectures, course_integrations, assignments):
            api.include_router(module.router)
        api.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(api)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.addCleanup(self.client.close)

    def request(self, method, path, user=1, **kwargs):
        token = create_access_token({"sub": str(user)})
        return self.client.request(method, path, headers={"Authorization": f"Bearer {token}"}, **kwargs)

    def create_batch(self):
        response = self.request("POST", "/training/batches", json={
            "course_id": 1, "trainer_id": 2, "name": "October Morning", "code": "FS-OCT-A",
            "start_date": "2026-10-01", "end_date": "2026-12-01", "capacity": 1,
            "certificate_min_progress": 0, "certificate_min_attendance": 0,
        })
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_batch_capacity_modules_progress_and_certificate(self):
        batch = self.create_batch()
        self.assertEqual(self.request("POST", f"/training/batches/{batch['id']}/learners", json={"student_id": 3}).status_code, 201)
        self.assertEqual(self.request("POST", f"/training/batches/{batch['id']}/learners", json={"student_id": 4}).status_code, 409)
        module = self.request("POST", f"/training/batches/{batch['id']}/modules", user=2,
                              json={"title": "Foundations", "published": True}).json()
        lesson = self.request("POST", f"/training/modules/{module['id']}/lessons", user=2,
                              json={"title": "Environment setup"}).json()
        self.assertEqual(self.request("POST", f"/training/lessons/{lesson['id']}/complete", user=3).status_code, 201)
        completed = self.request("PATCH", f"/training/batches/{batch['id']}", json={"status": "completed"})
        self.assertEqual(completed.status_code, 200, completed.text)
        certificate = self.request("POST", f"/training/batches/{batch['id']}/certificates/3", user=2)
        self.assertEqual(certificate.status_code, 201, certificate.text)
        self.assertTrue(certificate.json()["certificate_number"].startswith("EKT-"))

    def test_reenrollment_respects_capacity_and_roster_is_private(self):
        batch = self.create_batch()
        members = f"/training/batches/{batch['id']}/learners"
        self.assertEqual(self.request("POST", members, json={"student_id": 3}).status_code, 201)
        self.assertEqual(self.request("GET", members, user=3).status_code, 403)
        self.assertEqual(self.request("GET", members, user=2).status_code, 200)
        self.assertEqual(self.request("DELETE", f"{members}/3").status_code, 204)
        self.assertEqual(self.request("POST", members, json={"student_id": 4}).status_code, 201)
        self.assertEqual(self.request("POST", members, json={"student_id": 3}).status_code, 409)
        self.assertEqual(self.request("DELETE", f"{members}/4").status_code, 204)
        self.assertEqual(self.request("POST", members, json={"student_id": 3}).status_code, 201)

    def test_csv_rejects_conflicting_learner_identifiers_and_null_batch_settings(self):
        batch = self.create_batch()
        path = f"/training/batches/{batch['id']}"
        response = self.request("POST", f"{path}/learners/csv", files={
            "file": ("learners.csv", "email,institutional_id\none@skills.example,L002\n", "text/csv"),
        })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["added"], 0)
        self.assertEqual(len(response.json()["errors"]), 1)
        self.assertEqual(self.request("PATCH", path, json={"capacity": None}).status_code, 422)

    def test_sessions_require_explicit_batch_membership(self):
        batch = self.create_batch()
        self.request("POST", f"/training/batches/{batch['id']}/learners", json={"student_id": 3})
        session = self.request("POST", "/attendance/sessions", user=2,
                               json={"course_id": 1, "training_batch_id": batch["id"]})
        self.assertEqual(session.status_code, 201, session.text)
        self.assertEqual(session.json()["training_batch_id"], batch["id"])
        self.assertEqual(self.request("GET", f"/attendance/sessions/detail/{session.json()['id']}", user=3).status_code, 200)
        self.assertIn(self.request("GET", f"/attendance/sessions/detail/{session.json()['id']}", user=4).status_code, (403, 404))

    def test_training_attendance_counts_finalized_classes_and_scopes_learners(self):
        batch_id = self.create_batch()["id"]
        self.request("POST", f"/training/batches/{batch_id}/learners", json={"student_id": 3})
        membership = self.db.query(TrainingBatchEnrollment).filter_by(batch_id=batch_id, student_id=3).one()
        now = datetime.now(timezone.utc)
        membership.enrolled_at = now - timedelta(days=3)
        self.db.add_all([
            ClassSession(id=11, course_id=1, training_batch_id=batch_id, jitsi_room_id="finished-1",
                         scheduled_at=now - timedelta(days=2), ended_at=now),
            ClassSession(id=12, course_id=1, training_batch_id=batch_id, jitsi_room_id="finished-2",
                         scheduled_at=now - timedelta(days=1), ended_at=now),
            ClassSession(id=13, course_id=1, training_batch_id=batch_id, jitsi_room_id="live",
                         scheduled_at=now),
            ClassSession(id=14, course_id=1, training_batch_id=batch_id, jitsi_room_id="old",
                         scheduled_at=now - timedelta(days=4), ended_at=now - timedelta(days=4)),
        ])
        self.db.flush()
        # Historical duplicate rows must never count as two attended classes.
        self.db.add_all([Attendance(session_id=11, student_id=3, present=True),
                         Attendance(session_id=11, student_id=3, present=True)])
        self.db.commit()
        report = "/training/attendance?detailed=true"
        for role, held in [(1, 3), (2, 3), (3, 2)]:
            result = self.request("GET", report, user=role)
            self.assertEqual(result.status_code, 200, result.text)
            row = result.json()
            self.assertEqual((row["held"], row["attended"], row["missed"], row["percentage"]), (held, 1, 1, 50.0))
            self.assertEqual(len(row["batches"][0]["learners"]), 0 if role == 3 else 1)
        self.assertEqual(self.request("GET", report, user=4).json()["batches"], [])
        self.assertEqual(self.request("GET", report, user=5).status_code, 404)

    def test_external_links_and_assignment_policy(self):
        batch_id = self.create_batch()["id"]
        self.request("POST", f"/training/batches/{batch_id}/learners", json={"student_id": 3})
        path = "/course-integrations/1"
        link = {"title": "External quiz", "kind": "quiz", "url": "https://example.org/quiz"}
        self.assertEqual(self.request("POST", path, user=4, json=link).status_code, 403)
        self.assertEqual(self.request("POST", path, user=5, json=link).status_code, 404)
        self.assertEqual(self.request("POST", path, user=2, json={**link, "url": "http://example.org"}).status_code, 422)
        saved = self.request("POST", path, user=2, json=link)
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual(len(self.request("GET", "/course-integrations/", user=3).json()), 1)
        self.assertEqual(self.request("GET", "/course-integrations/", user=4).json(), [])
        self.assertEqual(self.request("GET", "/course-integrations/", user=5).json(), [])
        self.assertEqual(self.request("DELETE", f"{path}/{saved.json()['id']}", user=2).status_code, 204)
        payload = {"course_id": 1, "title": "Workbook", "submission_mode": "file"}
        created = self.request("POST", "/assignments/", user=2, json=payload)
        self.assertEqual(created.status_code, 201, created.text)
        assignment_id = created.json()["id"]
        submission = {"assignment_id": assignment_id, "file_url": "https://example.org/work"}
        self.assertEqual(self.request("POST", "/assignments/submit", user=3, json=submission).status_code, 422)
        edit = {"title": "Workbook", "max_marks": 100, "allow_late": False, "submission_mode": "link",
                "due_date": (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()}
        self.assertEqual(self.request("PATCH", f"/assignments/{assignment_id}", user=2, json=edit).status_code, 200)
        self.assertEqual(self.request("POST", "/assignments/submit", user=3, json=submission).status_code, 409)

    def test_trainer_schedule_is_batch_scoped(self):
        batch = self.create_batch()
        start = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
        response = self.request("POST", "/schedule", user=2, json={
            "course_id": 1, "training_batch_id": batch["id"], "title": "API workshop", "starts_at": start,
        })
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["training_batch_id"], batch["id"])

    def test_recording_upload_playback_and_membership_revocation(self):
        batch = self.create_batch()
        path = f"/training/batches/{batch['id']}"
        self.request("POST", f"{path}/learners", json={"student_id": 3})
        session = self.request("POST", "/attendance/sessions", user=2,
                               json={"course_id": 1, "training_batch_id": batch["id"]}).json()
        session_id = session["id"]
        self.assertEqual(self.request("PATCH", f"/attendance/sessions/{session_id}/end", user=2).status_code, 200)
        test_video = b"\x00\x00\x00\x18ftypisom" + b"0" * 120
        with TemporaryDirectory() as folder, patch.object(settings, "recording_storage_dir", str(Path(folder))):
            added = self.request("POST", f"/ai/lectures/sessions/{session_id}/recording", user=2,
                                 files={"file": ("class.mp4", test_video, "video/mp4")},
                                 data={"permissions_confirmed": "true"})
            self.assertEqual(added.status_code, 201, added.text)
            self.assertFalse(self.request("GET", f"{path}/classes", user=3).json()["sessions"][0]["recording_available"])
            self.assertEqual(self.request("POST", f"{path}/classes/{session_id}/playback", user=3).status_code, 404)
            self.assertEqual(self.request("PATCH", f"{path}/classes/{session_id}/recording-visibility?visible=true", user=3).status_code, 403)
            self.assertEqual(self.request("PATCH", f"{path}/classes/{session_id}/recording-visibility?visible=true", user=2).status_code, 200)
            self.assertTrue(self.request("GET", f"{path}/classes", user=3).json()["sessions"][0]["recording_available"])
            self.assertEqual(self.request("POST", f"{path}/classes/{session_id}/playback", user=4).status_code, 404)
            playback = self.request("POST", f"{path}/classes/{session_id}/playback", user=3)
            self.assertEqual(playback.status_code, 200, playback.text)
            ticket = playback.json()["ticket"]
            video_path = f"{path}/classes/{session_id}/recording"
            served = self.client.get(video_path, params={"ticket": ticket}, headers={"Range": "bytes=4-7"})
            self.assertEqual(served.status_code, 206, served.text)
            self.assertEqual(served.content, b"ftyp")
            self.assertEqual(served.headers["cache-control"], "private, no-store")
            self.assertEqual(self.client.get(video_path, params={"ticket": ticket}, headers={"Range": "bytes=200-"}).status_code, 416)
            self.assertEqual(self.client.get(video_path, params={"ticket": "invalid"}).status_code, 401)
            self.db.query(TrainingBatchEnrollment).filter_by(batch_id=batch["id"], student_id=3).delete()
            self.db.commit()
            self.assertEqual(self.client.get(video_path, params={"ticket": ticket}).status_code, 404)

    def test_drive_recording_lists_and_seeks_on_hosted_api_for_enrolled_learners(self):
        batch = self.create_batch()
        path = f"/training/batches/{batch['id']}"
        self.assertEqual(self.request("POST", f"{path}/learners", json={"student_id": 3}).status_code, 201)
        session = self.request("POST", "/attendance/sessions", user=2,
                               json={"course_id": 1, "training_batch_id": batch["id"]}).json()
        session_id = session["id"]
        path += f"/classes/{session_id}"
        payload = {"file_id": "TestDriveVideo_123", "permissions_confirmed": True}
        self.assertEqual(self.request("PUT", f"{path}/drive-recording", user=2, json=payload).status_code, 404)
        self.assertEqual(self.request("PATCH", f"/attendance/sessions/{session_id}/end", user=2).status_code, 200)
        self.db.add(GoogleDriveConnection(institution_id=1, user_id=2, google_email="trainer@gmail.com",
                                         encrypted_refresh_token="unused", scopes="drive.file"))
        self.db.commit()
        file = {"id": payload["file_id"], "name": "demo.mp4", "mimeType": "video/mp4", "size": 20}
        calls = []

        def serve(request):
            calls.append(request)
            return httpx.Response(206, headers={"Content-Range": "bytes 4-7/20", "Set-Cookie": "secret=1"},
                                  stream=httpx.ByteStream(b"ftyp"))

        google_client = httpx.Client(transport=httpx.MockTransport(serve))
        with patch.dict(os.environ, {"VERCEL": "1"}), patch.object(
                settings, "google_drive_oauth_client_id", "client"), patch.object(
                training, "validate_recording_file", return_value=file), patch.object(
                training, "refresh_access_token", return_value={"access_token": "server-only"}), patch(
                "app.integrations.google_drive.httpx.Client", return_value=google_client):
            added = self.request("PUT", f"{path}/drive-recording", user=2, json=payload)
            self.assertEqual(added.status_code, 200, added.text)
            unauthorized = self.request("GET", "/training/recordings", user=4).json()
            self.assertEqual(unauthorized["recordings"], [])
            listed = self.request("GET", "/training/recordings", user=3)
            self.assertEqual(listed.status_code, 200, listed.text)
            self.assertEqual([row["session_id"] for row in listed.json()["recordings"]], [session_id])
            self.assertNotIn(payload["file_id"], listed.text)
            self.assertEqual(self.request("POST", f"{path}/playback", user=4).status_code, 404)
            ticket = self.request("POST", f"{path}/playback", user=3).json()["ticket"]
            response = self.client.get(f"{path}/recording", params={"ticket": ticket},
                                       headers={"Range": "bytes=4-7"})
            self.assertEqual(response.status_code, 206, response.text)
            self.assertEqual(response.content, b"ftyp")
            self.assertEqual(response.headers["content-range"], "bytes 4-7/20")
            self.assertNotIn("set-cookie", response.headers)
            self.assertEqual(calls[0].headers["range"], "bytes=4-7")
            self.assertEqual(calls[0].headers["authorization"], "Bearer server-only")
            self.db.query(GoogleDriveConnection).filter_by(user_id=2).update({"google_email": "different@gmail.com"})
            self.db.commit()
            self.assertEqual(self.client.get(f"{path}/recording", params={"ticket": ticket}).status_code, 404)
            self.assertEqual(self.request("PATCH", f"{path}/recording-visibility?visible=false", user=2).status_code, 200)
            self.assertEqual(self.request("GET", "/training/recordings", user=3).json()["recordings"], [])
            self.assertEqual(self.client.get(f"{path}/recording", params={"ticket": ticket}).status_code, 401)
            self.assertEqual(len(calls), 1)

    def test_university_cannot_open_training_workspace(self):
        self.assertEqual(self.request("GET", "/training/batches", user=5).status_code, 404)


if __name__ == "__main__":
    unittest.main()
