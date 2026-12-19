"""Optional setup requests shown during institution registration."""

from app.models.institution import InstitutionType


SHARED_FEATURES = (
    ("branding", "Institution branding", "Set the institution name, logo, and default portal theme."),
    ("bulk_accounts", "Bulk account setup", "Set up staff and learner accounts from a CSV."),
    ("coursework", "Courses and enrollment", "Organize course workspaces and manage who can access them."),
    ("virtual_classroom", "Live classes and attendance", "Schedule video classes and track attendance."),
    ("calendar", "Calendar and scheduling", "Show scheduled classes in role-specific calendars."),
    ("assignments", "Assignments and grading", "Collect submissions and return marks."),
    ("quizzes", "Quizzes and auto-grading", "Create multiple-choice quizzes with automatic scoring."),
    ("study_materials", "Study materials", "Share notes and references within each course."),
    ("progress_insights", "Learner progress and insights", "Review attendance, missing work, and assessment results."),
    ("ai_assistant", "AI teaching and study tools", "Draft assessments, prepare lecture notes, and answer questions from course material."),
    ("programming_assessments", "Programming assessments", "Run and grade coding exercises using a configured code runner."),
    ("google_sign_in", "Google Workspace sign-in", "Allow provisioned users to sign in with an eligible institutional Google account."),
    ("password_recovery", "Password recovery email", "Configure an email sender for self-service password resets."),
)

FEATURES_BY_TYPE = {
    InstitutionType.university: SHARED_FEATURES + (
        ("erp_integration", "ERP integration", "Import institutional users and sync attendance with a configured ERP."),
        ("data_exchange", "Academic data exports", "Map records to templates for other academic systems."),
    ),
    InstitutionType.training_institution: SHARED_FEATURES + (
        ("batch_certificates", "Batch completion certificates", "Set eligibility rules and issue certificates to learners."),
        ("batch_recordings", "Class recordings in the learner dashboard", "Let enrolled learners replay completed batch sessions."),
    ),
}

MAX_FEATURE_REQUESTS = max(map(len, FEATURES_BY_TYPE.values()))


def feature_options(institution_type: InstitutionType) -> list[dict]:
    return [{"id": key, "label": label, "description": description}
            for key, label, description in FEATURES_BY_TYPE[institution_type]]
