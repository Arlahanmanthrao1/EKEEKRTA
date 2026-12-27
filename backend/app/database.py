from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.pool import NullPool
import os

from app.config import settings

# SQLite needs this flag for multi-threaded FastAPI access; Postgres ignores it.
database_url = settings.database_url
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
if os.getenv("VERCEL") and not database_url.startswith("postgresql+psycopg://"):
    raise RuntimeError("Vercel requires a hosted PostgreSQL DATABASE_URL; local SQLite cannot be deployed.")
connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {"connect_timeout": 10}
pool_options = {"poolclass": NullPool} if database_url.startswith("postgresql") else {}

engine = create_engine(database_url, connect_args=connect_args, pool_pre_ping=True, **pool_options)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def ensure_schema_compatibility():
    """Apply tiny additive upgrades while the project is still pre-Alembic.

    ``create_all`` cannot add columns to existing databases. These small,
    additive upgrades preserve existing records until Alembic is introduced.
    """
    # SQLAlchemy enums are native PostgreSQL types. Existing databases need the
    # operator value added before an operator account can be inserted.
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            connection.execute(text("ALTER TYPE userrole ADD VALUE IF NOT EXISTS 'platform_admin'"))

    inspector = inspect(engine)
    tables = inspector.get_table_names()
    if engine.dialect.name == "sqlite" and "class_sessions" in tables and "ended_at" not in {
        column["name"] for column in inspector.get_columns("class_sessions")
    }:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE class_sessions ADD COLUMN ended_at DATETIME"))

    additions = {
        "institutions": {
            "institution_type": "VARCHAR(32) NOT NULL DEFAULT 'university'",
            "default_theme": "VARCHAR(20) NOT NULL DEFAULT 'light'",
            "grading_scale_max": "FLOAT NOT NULL DEFAULT 10",
            "passing_grade_point": "FLOAT NOT NULL DEFAULT 4",
            "status": "VARCHAR(24) NOT NULL DEFAULT 'active'",
            "status_reason": "VARCHAR(500)",
            "created_at": "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
            "reviewed_at": "TIMESTAMP",
            "reviewed_by": "INTEGER REFERENCES users(id)",
            "ownership_verified_at": "TIMESTAMP",
            "requested_features": "JSON",
        },
        "users": {
            "program": "VARCHAR", "batch": "VARCHAR", "semester_number": "INTEGER", "section": "VARCHAR",
            "institutional_id": "VARCHAR(120)",
            "must_change_password": "BOOLEAN NOT NULL DEFAULT FALSE",
            "erp_password_initialized": "BOOLEAN NOT NULL DEFAULT FALSE",
            "session_version": "INTEGER NOT NULL DEFAULT 0",
        },
        "assignments": {"submission_mode": "VARCHAR(12) NOT NULL DEFAULT 'either'",
                        "allow_late": "BOOLEAN NOT NULL DEFAULT TRUE", "resource_url": "VARCHAR(2048)"},
        "submissions": {"file_name": "VARCHAR(255)", "file_size": "INTEGER", "feedback": "TEXT"},
        "programming_assessments": {"due_date": "TIMESTAMP"},
        "courses": {
            "course_type": "VARCHAR NOT NULL DEFAULT 'academic'", "program": "VARCHAR", "batch": "VARCHAR",
            "recording_drive_folder_id": "VARCHAR(180)",
            "semester_number": "INTEGER", "section": "VARCHAR",
            "enrollment_mode": "VARCHAR NOT NULL DEFAULT 'elective'",
            "credits": "FLOAT",
        },
        "ai_lecture_recordings": {
            "learner_visible": "BOOLEAN NOT NULL DEFAULT FALSE",
            "drive_upload_status": "VARCHAR(24) NOT NULL DEFAULT 'not_applicable'",
            "drive_file_id": "VARCHAR(180)", "drive_web_url": "VARCHAR(2048)",
            "drive_owner_id": "INTEGER", "drive_owner_email": "VARCHAR(254)",
            "drive_error_code": "VARCHAR(80)", "drive_uploaded_at": "TIMESTAMP",
        },
        "class_sessions": {
            "training_batch_id": "INTEGER REFERENCES training_batches(id)",
            "tracks_attendance": "BOOLEAN NOT NULL DEFAULT TRUE",
        },
        "scheduled_classes": {
            "provider": "VARCHAR(16) NOT NULL DEFAULT 'ekeekrta'",
            "meeting_url": "VARCHAR(2048)",
            "record_to_drive": "BOOLEAN NOT NULL DEFAULT FALSE",
            "training_batch_id": "INTEGER REFERENCES training_batches(id)",
        },
    }
    for table, expected in additions.items():
        if table not in tables:
            continue
        present = {column["name"] for column in inspect(engine).get_columns(table)}
        with engine.begin() as connection:
            for name, definition in expected.items():
                if name not in present:
                    qualifier = " IF NOT EXISTS" if engine.dialect.name == "postgresql" else ""
                    # SQLite rejects CURRENT_TIMESTAMP as an ALTER TABLE
                    # default. Add the legacy column without that default,
                    # backfill existing rows, and let the ORM's Python default
                    # populate new rows. Fresh databases still receive the
                    # model's server-side default through create_all().
                    applied_definition = definition
                    if engine.dialect.name == "sqlite" and name == "created_at":
                        applied_definition = "TIMESTAMP"
                    connection.execute(text(
                        f"ALTER TABLE {table} ADD COLUMN{qualifier} {name} {applied_definition}"
                    ))
                    if engine.dialect.name == "sqlite" and name == "created_at":
                        connection.execute(text(
                            f"UPDATE {table} SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL"
                        ))
    if "users" in tables:
        with engine.begin() as connection:
            connection.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_user_institutional_id "
                "ON users (institution_id, institutional_id) WHERE institutional_id IS NOT NULL"
            ))
    with engine.begin() as connection:
        if "class_sessions" in tables:
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_class_sessions_training_batch_id "
                "ON class_sessions (training_batch_id)"
            ))
        if "scheduled_classes" in tables:
            connection.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_scheduled_classes_training_batch_id "
                "ON scheduled_classes (training_batch_id)"
            ))


# Kept as a compatibility alias for existing imports and operator scripts.
ensure_local_schema_compatibility = ensure_schema_compatibility


def get_db():
    """FastAPI dependency that yields a DB session and always closes it."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
