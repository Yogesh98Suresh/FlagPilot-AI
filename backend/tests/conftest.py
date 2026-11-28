"""Shared pytest fixtures for FlagPilot AI backend tests."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.core.auth import TenantContext, get_tenant_context
from app.core.tenancy import organization_context
from app.models.db_models import LOCAL_ORGANIZATION_ID, OrganizationMembershipRecord, OrganizationRecord, UserRecord
from app.main import create_app


def make_test_settings(**overrides) -> Settings:
    defaults = {
        "app_env": "test",
        "demo_mode_enabled": True,
        "flagsmith_api_url": "https://api.flagsmith.com/api/v1",
        "flagsmith_api_token": SecretStr(""),
        "gemini_api_key": SecretStr(""),
        "openai_api_key": SecretStr(""),
        "ai_provider": "none",
        "allow_flagsmith_writes": False,
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture()
def db_session(tmp_path: Path) -> Generator[Session, None, None]:
    db_file = tmp_path / "test_flagpilot.db"
    engine = create_engine(
        f"sqlite:///{db_file}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, class_=Session)
    Base.metadata.create_all(bind=engine)
    session = TestingSessionLocal()
    try:
        if session.get(OrganizationRecord, LOCAL_ORGANIZATION_ID) is None:
            session.add(
                OrganizationRecord(
                    id=LOCAL_ORGANIZATION_ID,
                    slug="local-development",
                    name="Local Development",
                )
            )
            session.commit()
        test_user = UserRecord(id="usr-test", auth0_sub="auth0|test-actor", email="test@example.invalid", display_name="Test Actor")
        session.add(test_user)
        session.add(OrganizationMembershipRecord(id="mem-test", user_id=test_user.id, organization_id=LOCAL_ORGANIZATION_ID, role="owner", status="active"))
        session.commit()
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    app = create_app()
    test_settings = make_test_settings()

    def _override_db():
        yield db_session

    def _override_settings():
        return test_settings

    async def _override_tenant_context():
        user = db_session.get(UserRecord, "usr-test")
        org = db_session.get(OrganizationRecord, LOCAL_ORGANIZATION_ID)
        membership = db_session.get(OrganizationMembershipRecord, "mem-test")
        with organization_context(LOCAL_ORGANIZATION_ID):
            yield TenantContext(user=user, organization=org, membership=membership)

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_settings] = _override_settings
    app.dependency_overrides[get_tenant_context] = _override_tenant_context

    with TestClient(app) as c:
        yield c
