"""Disposable in-memory security fixtures. Never connect to application databases."""
import unittest
from datetime import date
from types import SimpleNamespace
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import app.models
from app.database import Base, get_db
from app.core.security import create_access_token
from app.models import User, UserRole, Course, Enrollment, Assignment, Submission, Quiz, Question, Attendance, ClassSession
from app.models.institution import Institution, InstitutionStatus, Department
from app.models.training import TrainingBatch, TrainingBatchEnrollment, TrainingLesson, TrainingModule
from app.routers import auth, institutions, users, courses, assignments, quiz, materials, attendance
from app.config import settings
from app.integrations.erp_client import sync_attendance_to_erp
from app.core.secret_box import encrypt_secret
from app.models.erp import ERPIntegration


class InstitutionAccessTest(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.db = sessionmaker(bind=self.engine)()
        self.db.add_all([Institution(id=1, name="Test Alpha", email_domain="alpha.edu"), Institution(id=2, name="Test Beta", email_domain="beta.edu")])
        self.db.flush()
        self.db.add_all([Department(institution_id=1, name="CS"), Department(institution_id=1, name="EC"), Department(institution_id=2, name="CS")])
        for ident, role, dept, inst in [(1,"admin",None,1),(2,"faculty","CS",1),(3,"student","CS",1),
                                      (4,"hod","CS",1),(5,"faculty","CS",1),(6,"student","EC",1),
                                      (7,"hod",None,1),(8,"faculty","EC",1),(9,"student","CS",1),
                                      (10,"admin",None,2),(11,"faculty","CS",2),(12,"student","CS",2),(13,"hod","CS",2)]:
            self.db.add(User(id=ident, name=f"Test {ident}", email=f"test{ident}@{'alpha' if inst == 1 else 'beta'}.edu",
                             role=UserRole(role), department=dept, institution_id=inst, hashed_password="unused"))
        self.db.flush()
        for ident, faculty, dept, inst, code in [(1,2,"CS",1,"CS101"),(2,5,"CS",1,"CS102"),(3,8,"EC",1,"EC101"),(4,11,"CS",2,"CS101")]:
            self.db.add(Course(id=ident, name=f"Test course {ident}", code=code, faculty_id=faculty, department=dept, institution_id=inst))
        self.db.flush()
        for student, course in [(3,1),(3,2),(3,3),(6,1),(12,4)]:
            self.db.add(Enrollment(student_id=student, course_id=course))
        for ident in range(1,5):
            self.db.add(Assignment(id=ident, course_id=ident, title="Test work", max_marks=100))
            self.db.add(Quiz(id=ident, course_id=ident, title="Test quiz"))
            self.db.add(ClassSession(id=ident, course_id=ident, jitsi_room_id=f"test-room-{ident}"))
        self.db.flush()
        for ident in range(1,5):
            student = 12 if ident == 4 else 3
            self.db.add(Submission(id=ident, student_id=student, assignment_id=ident, file_url="https://example.com/test"))
            self.db.add(Question(id=ident, quiz_id=ident, text="Test?", options=["A", "B"], correct_option=0))
            self.db.add(Attendance(session_id=ident, student_id=student, present=ident == 1, duration_minutes=40 if ident == 1 else 0))
        self.db.commit()
        api = FastAPI()
        for module in [auth, institutions, users, courses, assignments, quiz, materials, attendance]:
            api.include_router(module.router)
        api.dependency_overrides[get_db] = lambda: self.db
        self.client = TestClient(api)
        self.addCleanup(self.engine.dispose)
        self.addCleanup(self.db.close)
        self.addCleanup(self.client.close)

    def request(self, method, path, user=1, **kwargs):
        headers = {"Authorization": "Bearer " + create_access_token({"sub": str(user)})} if user else {}
        return self.client.request(method, path, headers=headers, **kwargs)

    def ids(self, path, user):
        response = self.request("GET", path, user)
        self.assertEqual(response.status_code, 200, response.text)
        return {entry["id"] for entry in response.json()}

    def test_role_directories(self):
        self.assertEqual(self.ids("/users/",1), set(range(1,10)))
        self.assertEqual(self.ids("/users/",4), {2,3,5,9})
        self.assertEqual(self.ids("/users/",2), {3,6})
        self.assertEqual(self.ids("/users/",7), set())
        self.assertEqual(self.request("GET","/users/",3).status_code,403)
        self.assertEqual(self.ids("/users/",10), {10,11,12,13})

    def test_admin_can_delete_unused_accounts_without_erasing_history(self):
        self.assertEqual(self.request("DELETE", "/users/9", 2).status_code, 403)
        self.assertEqual(self.request("DELETE", "/users/12", 1).status_code, 404)
        self.assertEqual(self.request("DELETE", "/users/1", 1).status_code, 409)
        self.assertEqual(self.request("DELETE", "/users/3", 1).status_code, 409)
        self.assertEqual(self.request("DELETE", "/users/9", 1).status_code, 204)
        self.assertIsNone(self.db.get(User, 9))

        # Removing an unused faculty account preserves the course and unassigns it.
        self.assertEqual(self.request("DELETE", "/users/5", 1).status_code, 204)
        self.assertIsNone(self.db.get(User, 5))
        self.assertIsNone(self.db.get(Course, 2).faculty_id)

    def test_course_catalogs_are_scoped(self):
        for user, expected in [(1,{1,2,3}),(2,{1}),(4,{1,2}),(7,set()),(3,{1,2}),(10,{4})]:
            self.assertEqual(self.ids("/courses/",user),expected)
        self.assertEqual(self.ids("/courses/enrolled",3),{1,2,3})
        self.assertEqual(self.ids("/courses/enrolled",9),set())

    def test_cross_institution_reads(self):
        paths = ["/courses/4", "/courses/4/students", "/assignments/course/4", "/assignments/4/submissions",
                 "/quizzes/course/4", "/quizzes/4", "/materials/course/4", "/attendance/sessions/4",
                 "/attendance/sessions/detail/4", "/attendance/summary/12", "/attendance/4/12"]
        for user in [1,2,3,4]:
            for path in paths:
                with self.subTest(user=user,path=path):
                    self.assertIn(self.request("GET",path,user).status_code,[403,404])

    def test_cross_institution_mutations_and_meeting_tokens(self):
        cases = [("POST","/courses/4/enroll",3,None), ("POST","/attendance/sessions",1,{"course_id":4}),
                 ("POST","/attendance/sessions/4/connection",1,None),
                 ("PATCH","/attendance/sessions/4/fullscreen",1,{"fullscreen_required":False}),
                 ("PATCH","/attendance/sessions/4/end",1,None),
                 ("POST","/assignments/",1,{"course_id":4,"title":"Denied"}),
                 ("POST","/assignments/submit",3,{"assignment_id":4,"file_url":"https://example.com/test"}),
                 ("POST","/assignments/submissions/4/grade?marks=10",1,None),
                 ("POST","/quizzes/",1,{"course_id":4,"title":"Denied","questions":[]}),
                 ("POST","/quizzes/attempt",3,{"quiz_id":4,"answers":{"4":0}}),
                 ("POST","/materials/",1,{"course_id":4,"title":"Denied","file_url":"https://example.com/test"}),
                 ("DELETE","/courses/4/students/12",2,None),
                 ("PATCH","/users/12",1,{"name":"Denied","department":"CS"}),
                 ("POST","/attendance/event",3,{"room_id":"test-room-4","course_id":4,"student_id":3,"event_type":"joined","timestamp":"2026-09-04T10:00:00Z"})]
        with patch("app.routers.attendance.meeting_connection") as mint:
            for method,path,user,payload in cases:
                with self.subTest(path=path):
                    response = self.request(method,path,user,json=payload) if payload is not None else self.request(method,path,user)
                    self.assertIn(response.status_code,[403,404],response.text)
            mint.assert_not_called()
        self.assertIsNone(self.db.get(ClassSession,4).ended_at)
        self.assertIsNone(self.db.get(Submission,4).marks_obtained)
        self.assertEqual(self.db.query(Enrollment).count(),5)

    def test_assignment_edit_and_feedback_preserve_existing_grades(self):
        created = self.request("POST", "/assignments/", 2, json={
            "course_id": 1, "title": "  Written exercise  ", "max_marks": 20,
        })
        self.assertEqual(created.status_code, 201, created.text)
        assignment_id = created.json()["id"]
        self.assertEqual(created.json()["title"], "Written exercise")
        changes = {"title": "Updated exercise", "max_marks": 25, "description": "Show your work."}
        self.assertEqual(self.request("PATCH", f"/assignments/{assignment_id}", 2, json=changes).status_code, 200)
        submitted = self.request("POST", "/assignments/submit", 3, json={
            "assignment_id": assignment_id, "file_url": "https://example.com/file",
        })
        self.assertEqual(submitted.status_code, 201, submitted.text)
        grade = self.request("POST", f"/assignments/submissions/{submitted.json()['id']}/grade", 2, json={
            "marks": 25, "feedback": "Clear explanation.",
        })
        self.assertEqual(grade.status_code, 200, grade.text)
        received = self.request("GET", "/assignments/submissions/me", 3).json()
        self.assertEqual(next(row["feedback"] for row in received if row["id"] == submitted.json()["id"]), "Clear explanation.")
        changes["max_marks"] = 20
        self.assertEqual(self.request("PATCH", f"/assignments/{assignment_id}", 2, json=changes).status_code, 409)

    def test_managed_assignment_upload_and_read_are_scoped(self):
        content = b"%PDF-1.7\nAssignment test"
        file = {"file": ("report.pdf", content, "application/pdf")}
        self.assertEqual(self.request("POST", "/assignments/1/upload", 9, files=file).status_code, 403)
        self.assertEqual(self.request("POST", "/assignments/1/upload", 12, files=file).status_code, 404)
        result = self.request("POST", "/assignments/1/upload", 3, files=file)
        self.assertEqual(result.status_code, 201, result.text)
        self.assertEqual(result.json()["file_name"], "report.pdf")
        self.assertEqual(result.json()["file_size"], len(content))
        self.assertIsNone(result.json()["file_url"])
        file_url = f"/assignments/submissions/{result.json()['id']}/file"
        for user in (1, 2, 3):
            downloaded = self.request("GET", file_url, user)
            self.assertEqual(downloaded.content, content)
            self.assertTrue(downloaded.headers["content-disposition"].startswith("attachment;"))
            self.assertEqual(downloaded.headers["cache-control"], "private, no-store")
        self.assertEqual(self.request("GET", file_url, 6).status_code, 404)
        self.assertEqual(self.request("GET", file_url, 5).status_code, 403)
        self.assertEqual(self.request("GET", file_url, 10).status_code, 404)
        self.assertEqual(self.request("GET", "/assignments/submissions/1/file", 2).status_code, 404)
        graded = self.request("POST", f"/assignments/submissions/{result.json()['id']}/grade?marks=40", 2)
        self.assertEqual(graded.json()["marks_obtained"], 40)

    def test_invalid_assignment_files_leave_no_submission(self):
        for name, content, expected in (
            ("fake.pdf", b"<html>wrong type</html>", 415),
            ("empty.pdf", b"", 422),
            ("large.pdf", b"%PDF-" + b"x" * assignments.MAX_UPLOAD_BYTES, 413),
        ):
            with self.subTest(file=name):
                result = self.request("POST", "/assignments/1/upload", 3, files={"file": (name, content)})
                self.assertEqual(result.status_code, expected, result.text)
        self.assertEqual(self.db.query(Submission).count(), 4)

    def test_faculty_cannot_manage_other_faculty_course(self):
        for path,payload in [("/assignments/",{"course_id":2,"title":"Denied"}),
                             ("/quizzes/",{"course_id":2,"title":"Denied","questions":[]}),
                             ("/attendance/sessions",{"course_id":2})]:
            self.assertEqual(self.request("POST",path,2,json=payload).status_code,403)
        self.assertEqual(self.request("POST","/assignments/submissions/2/grade?marks=10",2).status_code,403)

    def test_hod_has_no_admin_or_teaching_writes(self):
        for path,payload in [("/auth/register",{"name":"Denied","email":"denied@alpha.edu","password":"test-password","department":"CS"}),
                             ("/auth/register-hod",{"name":"Denied","email":"denied@alpha.edu","password":"test-password","department":"CS"}),
                             ("/institutions/departments",{"name":"Denied"}),
                             ("/courses/",{"name":"Denied","code":"DENY","department":"CS"}),
                             ("/attendance/sessions",{"course_id":1})]:
            self.assertEqual(self.request("POST",path,4,json=payload).status_code,403)
        self.assertEqual(self.request("PATCH","/users/3",4,json={"name":"Denied","department":"CS"}).status_code,403)
        self.assertEqual(self.request("POST","/attendance/sessions/1/connection",4).status_code,403)

    def test_unenrolled_student_cannot_access_coursework(self):
        for path in ["/assignments/course/1","/quizzes/1","/materials/course/1","/attendance/sessions/detail/1"]:
            self.assertEqual(self.request("GET",path,9).status_code,403)
        self.assertEqual(self.request("POST","/assignments/submit",9,json={"assignment_id":1,"file_url":"https://example.com/test"}).status_code,403)
        self.assertEqual(self.request("POST","/quizzes/attempt",9,json={"quiz_id":1,"answers":{}}).status_code,403)

    def test_attendance_aggregates_do_not_leak_other_courses(self):
        for user,total in [(1,3),(2,1),(4,2),(3,3)]:
            response=self.request("GET","/attendance/summary/3",user)
            self.assertEqual(response.status_code,200,response.text)
            self.assertEqual(response.json()["total_sessions"],total)
        self.assertEqual(self.request("GET","/attendance/summary/6",4).status_code,404)
        self.assertEqual(self.request("GET","/attendance/summary/3",9).status_code,404)
        self.assertEqual(self.request("GET","/attendance/2/6",5).status_code,404)

    def test_valid_workflows_and_no_correct_answer_disclosure(self):
        response = self.request("GET","/quizzes/1",3)
        self.assertEqual(response.status_code,200)
        self.assertNotIn("correct_option",response.text)
        self.assertEqual(self.request("POST","/quizzes/attempt",3,json={"quiz_id":1,"answers":{"1":0}}).json()["score"],100)
        self.assertEqual(self.request("POST","/assignments/submissions/1/grade?marks=85",2).status_code,200)
        self.assertEqual(self.request("POST","/assignments/submissions/1/grade?marks=101",2).status_code,422)
        self.assertEqual(self.request("POST","/assignments/submit",3,json={"assignment_id":1,"file_url":"https://example.com/test"}).status_code,201)

    def test_registration_and_department_validation(self):
        payload={"name":"Test new HOD","email":"new@alpha.edu","password":"test-password-123","department":"CS","institutional_id":"EMP-001"}
        response=self.request("POST","/auth/register-hod",1,json=payload)
        self.assertEqual(response.status_code,201,response.text)
        self.assertEqual(response.json()["role"],"hod")
        self.assertEqual(response.json()["institution_id"],1)
        for invalid in [{"department":None},{"department":"Unknown"},{"email":"test@beta.edu"},{"institution_id":2},{"role":"admin"}]:
            self.assertEqual(self.request("POST","/auth/register-hod",1,json={**payload,**invalid}).status_code,422)
        self.assertEqual(self.request("POST","/institutions/departments",1,json={"name":" cs "}).status_code,409)
        self.assertEqual(self.request("POST","/institutions/departments",1,json={"name":"Physics"}).status_code,201)
        self.assertEqual(self.request("PATCH","/users/7",1,json={"name":"Test assigned HOD","department":"CS","institutional_id":"EMP-007"}).status_code,200)
        self.assertEqual(self.ids("/users/",7),{2,3,5,9})

    def test_institution_registration_atomicity_and_profile(self):
        uploaded_logo="data:image/png;base64,iVBORw0KGgo="
        payload={"institution":{"institution_type":"training_institution","name":"Test new institution","email":"office@gamma.edu","logo_url":uploaded_logo},
                 "administrator":{"name":"Test admin","email":"admin@gamma.edu","password":"secure-test-password"},
                 "requested_features":["batch_certificates","virtual_classroom"]}
        def register_with_dns():
            challenge = self.request("POST", "/institutions/registration-challenge", None, json={
                "institution_email": payload["institution"]["email"],
                "administrator_email": payload["administrator"]["email"],
            }).json()
            with patch("app.core.institution_ownership.dns.resolver.resolve", return_value=[
                SimpleNamespace(strings=(challenge["record_value"].encode(),)),
            ]):
                return self.request("POST", "/institutions/register", None,
                                    json={**payload, "ownership_challenge": challenge["challenge"]})

        self.assertEqual(self.request("POST", "/institutions/register", None, json=payload).status_code, 422)
        self.assertEqual(self.db.query(Institution).count(), 2)
        response = register_with_dns()
        self.assertEqual(response.status_code,201,response.text)
        ident=response.json()["id"]
        self.assertEqual(self.db.get(Institution,3).logo_url,uploaded_logo)
        self.assertEqual(self.db.get(Institution,3).institution_type,"training_institution")
        self.assertIsNotNone(self.db.get(Institution, 3).ownership_verified_at)
        self.assertEqual(response.json()["institution"]["institution_type"],"training_institution")
        self.assertEqual(response.json()["institution"]["requested_features"], ["virtual_classroom", "batch_certificates"])
        self.assertEqual(response.json()["institution"]["status"], "pending")
        self.assertEqual(response.json()["role"],"admin")
        self.assertEqual(self.request("GET", "/users/", ident).status_code, 403)
        receipt = response.json()["application_receipt"]
        status_path = "/institutions/application-status"
        result = self.request("POST", status_path, None, json={"receipt": receipt})
        self.assertEqual(result.json(), {"institution_name": "Test new institution", "status": "pending"})
        self.assertEqual(result.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/institutions/current", headers={"Authorization": f"Bearer {receipt}"}).status_code, 401)
        self.assertEqual(self.request("POST", status_path, None, json={"receipt": create_access_token({"sub": str(ident)})}).status_code, 404)
        self.assertEqual(self.request("POST", status_path, None, json={"receipt": "wrong"}).status_code, 404)
        self.assertEqual(register_with_dns().json()["id"], ident)
        self.assertEqual(self.db.query(Institution).count(), 3)
        # Platform review is covered separately. Activate this fixture so the
        # remaining test can exercise training-institution behavior.
        self.db.get(Institution,3).status = InstitutionStatus.active.value
        self.db.commit()
        self.assertEqual(self.request("POST", status_path, None, json={"receipt": receipt}).json()["status"], "active")
        setup_path = "/institutions/current/onboarding"
        data = self.request("GET", setup_path, ident).json()
        for key in ("department", "instructor", "student", "program", "batch", "enrollment", "lesson"):
            self.assertFalse(data[key], key)
        self.assertTrue(data["logo"])
        self.assertNotIn("erp_enabled", data)
        self.assertNotIn("hod", data)
        self.assertEqual(self.ids("/users/",ident),{ident})
        self.assertEqual(self.request("POST", "/institutions/departments", ident,
                                      json={"name": "Web Development"}).status_code, 201)
        learner = {"name": "Training learner", "email": "learner@gamma.edu", "password": "secure-training-password",
                   "department": "Web Development", "institutional_id": "LEARN-001"}
        created_learner = self.request("POST", "/auth/register", ident, json=learner)
        self.assertEqual(created_learner.status_code, 201, created_learner.text)
        self.assertIsNone(created_learner.json()["semester_number"])
        trainer = {**learner, "name": "Training trainer", "email": "trainer@gamma.edu", "institutional_id": "TRAIN-001"}
        created_trainer = self.request("POST", "/auth/register-faculty", ident, json=trainer)
        self.assertEqual(created_trainer.status_code, 201)
        training_course = {"name": "Full Stack Development", "code": "FSD-SEP-26",
                           "department": "Web Development", "batch": "September 2026",
                           "enrollment_mode": "compulsory",
                           "recording_drive_folder_id": "Folder_1234567890"}
        self.assertEqual(self.request("POST", "/courses/", created_trainer.json()["id"],
                                      json={**training_course, "code": "BAD-DRIVE",
                                            "recording_drive_folder_id": "bad"}).status_code, 422)
        with patch("app.routers.courses.validate_drive_folder", return_value={"id": "Folder_1234567890", "name": "Recordings"}):
            created_batch = self.request("POST", "/courses/", created_trainer.json()["id"], json=training_course)
        self.assertEqual(created_batch.status_code, 201, created_batch.text)
        self.assertEqual(created_batch.json()["batch"], "September 2026")
        self.assertTrue(created_batch.json()["recording_drive_folder_configured"])
        self.assertNotIn("recording_drive_folder_id", created_batch.text)
        self.assertNotIn("Folder_1234567890", created_batch.text)
        self.assertIn(created_batch.json()["id"], self.ids("/courses/enrolled", created_learner.json()["id"]))
        data = self.request("GET", setup_path, ident).json()
        for key in ("department", "instructor", "student", "program"):
            self.assertTrue(data[key], key)
        self.assertFalse(data["enrollment"])  # Course enrollment cannot substitute for a batch membership.
        batch = TrainingBatch(institution_id=3, code="TEST", name="Test training batch",
                              course_id=created_batch.json()["id"], trainer_id=created_trainer.json()["id"],
                              start_date=date(2026, 9, 1), end_date=date(2026, 12, 1))
        self.db.add(batch)
        self.db.flush()
        module = TrainingModule(batch_id=batch.id, title="First module", position=1, published=True)
        self.db.add_all([
            module,
            TrainingBatchEnrollment(batch_id=batch.id, student_id=3),  # Foreign tenant cannot count.
            TrainingBatchEnrollment(batch_id=batch.id, student_id=created_learner.json()["id"], status="withdrawn"),
        ])
        self.db.commit()
        data = self.request("GET", setup_path, ident).json()
        self.assertTrue(data["batch"])
        self.assertEqual(data["setup_batch_id"], batch.id)
        self.assertFalse(data["enrollment"])
        self.assertFalse(data["lesson"])
        self.db.query(TrainingBatchEnrollment).filter_by(batch_id=batch.id, status="withdrawn").one().status = "active"
        self.db.add(TrainingLesson(module_id=module.id, title="First lesson", position=1))
        self.db.commit()
        data = self.request("GET", setup_path, ident).json()
        self.assertTrue(data["enrollment"])
        self.assertTrue(data["lesson"])
        self.assertEqual(self.request("POST", "/auth/register-hod", ident,
                                      json={**trainer, "email": "hod@gamma.edu", "institutional_id": "HOD-001"}).status_code, 403)
        self.assertEqual(self.request("POST", "/users/students/promote", ident, json={
            "department": "Web Development", "program": "Training", "batch": "2026",
            "from_semester": 1, "to_semester": 2}).status_code, 403)
        self.assertNotIn("password",response.text)
        self.assertEqual(register_with_dns().status_code, 409)
        self.assertEqual(self.db.query(Institution).count(),3)
        # An administrator email collision must roll back the new institution too.
        self.db.add(User(name="Test orphan",email="taken@delta.edu",role=UserRole.student,hashed_password="unused"))
        self.db.commit()
        payload["institution"]["email"]="office@delta.edu"
        payload["administrator"]["email"]="taken@delta.edu"
        self.assertEqual(register_with_dns().status_code, 409)
        self.assertEqual(self.db.query(Institution).count(),3)
        update={"name":"Renamed test institution","email":"office@gamma.edu","address":"Test address","logo_url":None}
        self.assertEqual(self.request("PATCH","/institutions/current",ident,json=update).status_code,200)
        self.assertEqual(self.db.get(Institution,1).name,"Test Alpha")
        self.assertEqual(self.request("PATCH","/institutions/current",3,json=update).status_code,403)
        self.assertEqual(self.request("PATCH","/institutions/current",ident,json={**update,"email":"office@beta.edu"}).status_code,422)
        invalid_logo={**update,"logo_url":"data:image/png;base64,bm90LWFuLWltYWdl"}
        self.assertEqual(self.request("PATCH","/institutions/current",ident,json=invalid_logo).status_code,422)

    def test_university_onboarding_requires_an_institution_admin_and_scoped_records(self):
        path = "/institutions/current/onboarding"
        self.assertEqual(self.request("GET", path, None).status_code, 401)
        for role_id in (2, 3, 4):
            self.assertEqual(self.request("GET", path, role_id).status_code, 403)
        result = self.request("GET", path, 1)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.headers["cache-control"], "private, no-store")
        self.assertTrue(result.json()["course"])
        self.assertTrue(result.json()["enrollment"])
        self.assertNotIn("batch", result.json())
        self.db.query(Enrollment).filter_by(course_id=4).delete()
        self.db.add(Enrollment(course_id=4, student_id=3))
        self.db.commit()
        beta = self.request("GET", path, 10).json()
        self.assertTrue(beta["course"])
        self.assertFalse(beta["enrollment"])
        self.db.get(Course, 4).faculty_id = 2
        self.db.commit()
        self.assertFalse(self.request("GET", path, 10).json()["course"])

    def test_dns_verification_upgrades_original_pending_application(self):
        from app.core.security import hash_password

        pending = Institution(name="Original registration", email="office@gamma.edu",
                              email_domain="gamma.edu", status=InstitutionStatus.pending.value)
        self.db.add(pending)
        self.db.flush()
        administrator = User(name="Original administrator", email="admin@gamma.edu",
                             role=UserRole.admin, institution_id=pending.id,
                             hashed_password=hash_password("original-secure-password"))
        self.db.add(administrator)
        self.db.commit()
        challenge = self.request("POST", "/institutions/registration-challenge", None, json={
            "institution_email": pending.email, "administrator_email": administrator.email,
        }).json()
        payload = {
            "institution": {"name": "Replacement details", "email": pending.email, "institution_type": "university"},
            "administrator": {"name": "Replacement admin", "email": administrator.email, "password": "wrong-long-password"},
            "ownership_challenge": challenge["challenge"],
        }
        with patch("app.core.institution_ownership.dns.resolver.resolve", return_value=[
            SimpleNamespace(strings=(challenge["record_value"].encode(),)),
        ]):
            self.assertEqual(self.request("POST", "/institutions/register", None, json=payload).status_code, 409)
            self.assertIsNone(pending.ownership_verified_at)
            payload["administrator"]["password"] = "original-secure-password"
            response = self.request("POST", "/institutions/register", None, json=payload)
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["id"], administrator.id)
        self.assertEqual(pending.name, "Original registration")
        self.assertEqual(pending.status, InstitutionStatus.pending.value)
        self.assertIsNotNone(pending.ownership_verified_at)

    def test_registration_feature_catalog_and_invalid_selections(self):
        response = self.request("GET", "/institutions/registration-features", None)
        self.assertEqual(response.status_code, 200, response.text)
        catalog = response.json()
        university = {feature["id"] for feature in catalog["university"]}
        training = {feature["id"] for feature in catalog["training_institution"]}
        self.assertIn("erp_integration", university)
        self.assertNotIn("erp_integration", training)
        self.assertIn("batch_certificates", training)
        self.assertNotIn("batch_certificates", university)
        common = university & training
        self.assertEqual(common, {
            "branding", "bulk_accounts", "coursework", "virtual_classroom", "calendar",
            "assignments", "quizzes", "study_materials", "progress_insights", "ai_assistant",
            "programming_assessments", "google_sign_in", "password_recovery",
        })
        all_choices = self.request("POST", "/institutions/register", None, json={
            "institution": {"institution_type": "training_institution", "name": "Test Academy", "email": "office@gamma.edu"},
            "administrator": {"name": "Test Admin", "email": "admin@gamma.edu", "password": "secure-test-password"},
            "requested_features": sorted(training),
        })
        self.assertEqual(all_choices.status_code, 422)
        self.assertIn("domain verification record", all_choices.text)
        for choices in (["erp_integration"], ["custom_feature"], ["ai_assistant", "ai_assistant"]):
            result = self.request("POST", "/institutions/register", None, json={
                "institution": {"institution_type": "training_institution", "name": "Test Academy",
                                "email": "office@gamma.edu"},
                "administrator": {"name": "Test Admin", "email": "admin@gamma.edu", "password": "secure-test-password"},
                "requested_features": choices,
            })
            self.assertEqual(result.status_code, 422)
            self.assertIn("features available", result.text)

    def test_only_admin_can_change_institution_default_theme(self):
        response = self.request("PATCH", "/institutions/current/theme", 1, json={"default_theme": "dark"})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["default_theme"], "dark")
        self.assertEqual(self.db.get(Institution, 1).default_theme, "dark")
        self.assertEqual(self.db.get(Institution, 2).default_theme, "light")
        for user in [2, 3, 4]:
            self.assertEqual(self.request("PATCH", "/institutions/current/theme", user,
                                          json={"default_theme": "system"}).status_code, 403)
        self.assertEqual(self.request("PATCH", "/institutions/current/theme", 1,
                                      json={"default_theme": "neon"}).status_code, 422)

    def test_grading_rules_and_course_credits_follow_their_owners(self):
        grading = self.request("PATCH", "/institutions/current/grading", 1,
                               json={"grading_scale_max": 10, "passing_grade_point": 5})
        self.assertEqual(grading.status_code, 200, grading.text)
        self.assertEqual(grading.json()["passing_grade_point"], 5)
        self.assertEqual(self.request("PATCH", "/institutions/current/grading", 2,
                                      json={"grading_scale_max": 10, "passing_grade_point": 4}).status_code, 403)
        self.assertEqual(self.request("PATCH", "/institutions/current/grading", 1,
                                      json={"grading_scale_max": 10, "passing_grade_point": 11}).status_code, 422)

        owned = self.request("PATCH", "/courses/1/credits", 2, json={"credits": 4})
        self.assertEqual(owned.status_code, 200, owned.text)
        self.assertEqual(owned.json()["credits"], 4)
        self.assertEqual(self.request("PATCH", "/courses/2/credits", 2, json={"credits": 3}).status_code, 403)
        self.assertEqual(self.request("PATCH", "/courses/1/credits", 3, json={"credits": 3}).status_code, 403)
        self.assertEqual(self.request("PATCH", "/courses/4/credits", 1, json={"credits": 3}).status_code, 404)

    def test_unassigned_accounts_and_invalid_tokens_fail_closed(self):
        self.db.get(User,9).institution_id=None
        self.db.commit()
        self.assertEqual(self.request("GET","/auth/me",9).status_code,403)
        self.assertEqual(self.request("GET","/auth/me","bad-subject").status_code,401)
        self.assertEqual(self.request("GET","/institutions/current",None).status_code,401)

    def test_erp_only_receives_configured_institution(self):
        self.db.add(ERPIntegration(institution_id=1, base_url="https://erp.example.com",
                                   encrypted_api_token=encrypt_secret("isolated-test-token"), enabled=True))
        self.db.commit()
        with patch("app.integrations.erp_client.httpx.post") as post:
            post.return_value.status_code = 200
            # Beta has no integration and must never use Alpha's connection.
            self.assertFalse(sync_attendance_to_erp(self.db, self.db.query(Attendance).filter(Attendance.session_id == 4).one(),
                                                     self.db.get(User,12), self.db.get(Course,4), self.db.get(ClassSession,4)))
            post.assert_not_called()
            self.assertTrue(sync_attendance_to_erp(self.db, self.db.query(Attendance).filter(Attendance.session_id == 1).one(),
                                                    self.db.get(User,3), self.db.get(Course,1), self.db.get(ClassSession,1)))
            post.assert_called_once()
            self.assertNotIn("isolated-test-token", self.db.query(ERPIntegration).filter_by(institution_id=1).one().encrypted_api_token)

    def test_migrated_institution_admin_bootstrap_never_promotes_accounts(self):
        from scripts.create_institution_admin import bootstrap
        from app.schemas.user import UserCreate
        institution=Institution(name="Test migrated",email_domain="migrated.edu")
        self.db.add(institution);self.db.commit()
        details=UserCreate(name="Test admin",email="admin@migrated.edu",password="test-admin-password")
        created=bootstrap(self.db,"migrated.edu",details)
        self.db.commit()
        self.assertEqual(created.institution_id,institution.id)
        self.assertEqual(created.role,UserRole.admin)
        with self.assertRaises(ValueError):
            bootstrap(self.db,"migrated.edu",UserCreate(name="Other admin",email="other@migrated.edu",password="test-admin-password"))
        self.db.rollback()
        with self.assertRaises(ValueError):
            bootstrap(self.db,"alpha.edu",UserCreate(name="Test student",email="test3@alpha.edu",password="test-admin-password"))
        self.db.rollback()
        self.assertEqual(self.db.get(User,3).role,UserRole.student)

    def test_course_code_can_repeat_only_in_another_institution(self):
        payload={"name":"Test course","code":"NEW101","department":"CS","program":"B.Tech CS","batch":"2026-2030","semester_number":1}
        self.assertEqual(self.request("POST","/courses/",2,json=payload).status_code,201)
        self.assertEqual(self.request("POST","/courses/",11,json=payload).status_code,201)
        self.assertEqual(self.request("POST","/courses/",2,json=payload).status_code,400)

    def test_course_type_is_saved_and_validated(self):
        payload={"name":"Coding club","code":"CLUB101","department":"CS","course_type":"non_academic"}
        created=self.request("POST","/courses/",2,json=payload)
        self.assertEqual(created.status_code,201,created.text)
        self.assertEqual(created.json()["course_type"],"non_academic")
        invalid=self.request("POST","/courses/",2,json={**payload,"code":"CLUB102","course_type":"other"})
        self.assertEqual(invalid.status_code,422)

    def test_removed_enrollment_excludes_that_course_from_faculty_summary(self):
        self.db.get(Course,2).faculty_id=2
        self.db.query(Enrollment).filter(Enrollment.course_id == 1,Enrollment.student_id == 3).delete()
        self.db.commit()
        summary=self.request("GET","/attendance/summary/3",2)
        self.assertEqual(summary.status_code,200)
        self.assertEqual(summary.json()["total_sessions"],1)
        self.assertEqual(summary.json()["present_count"],0)


if __name__ == "__main__":
    unittest.main()
