"""SQLite persistence setup using SQLAlchemy 2.0 with durability & path safeguards."""

from collections.abc import Generator

from fastapi import HTTPException
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings, resolve_database_url


class Base(DeclarativeBase):
    pass


def _configure_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """Enable WAL journaling, foreign keys, and busy_timeout for SQLite safety."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON;")
        cursor.execute("PRAGMA journal_mode=WAL;")
        cursor.execute("PRAGMA synchronous=NORMAL;")
        cursor.execute("PRAGMA busy_timeout=5000;")
    finally:
        cursor.close()


def create_engine_for_url(database_url: str) -> Engine:
    resolved_url = resolve_database_url(database_url)
    is_sqlite = resolved_url.startswith("sqlite")
    connect_args = {"check_same_thread": False, "timeout": 15} if is_sqlite else {}
    eng = create_engine(resolved_url, connect_args=connect_args, future=True)
    if is_sqlite:
        event.listen(eng, "connect", _configure_sqlite_pragmas)
    return eng


settings = get_settings()
engine = create_engine_for_url(settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)


def ensure_database_ready(session: Session) -> None:
    """Fail closed on legacy/unmigrated schemas without performing DDL."""
    inspector = inspect(session.connection())
    required_tables = {
        "organizations",
        "users",
        "organization_memberships",
        "investigations",
        "approvals",
        "feature_proposals",
        "audit_logs",
        "alembic_version",
    }
    existing_tables = set(inspector.get_table_names())
    ready = required_tables.issubset(existing_tables)
    if ready:
        ready = all(
            "organization_id" in {column["name"] for column in inspector.get_columns(table)}
            for table in ("investigations", "approvals", "feature_proposals", "audit_logs")
        )
    revisions = (
        session.execute(text("SELECT version_num FROM alembic_version")).scalars().all()
        if "alembic_version" in existing_tables
        else []
    )
    if not ready or revisions != ["0004_verified_proposal_requesters"]:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "database_migration_required",
                "message": (
                    "Database schema is not at the required revision. Back up the database, then follow "
                    "docs/database_migration_strategy.md to back up the database and run Alembic explicitly."
                ),
            },
        )


def init_db(target_engine: Engine | None = None) -> None:
    """Explicitly create a fresh schema for tests/development; never called at app startup."""
    from app.models.db_models import LOCAL_ORGANIZATION_ID, OrganizationRecord

    target = target_engine or engine
    Base.metadata.create_all(bind=target)
    session_factory = sessionmaker(bind=target, class_=Session, autoflush=False, autocommit=False)
    with session_factory() as session:
        if session.get(OrganizationRecord, LOCAL_ORGANIZATION_ID) is None:
            session.add(
                OrganizationRecord(
                    id=LOCAL_ORGANIZATION_ID,
                    slug="local-development",
                    name="Local Development",
                )
            )
            session.commit()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped database session."""
    db = SessionLocal()
    try:
        ensure_database_ready(db)
        yield db
    finally:
        db.close()
