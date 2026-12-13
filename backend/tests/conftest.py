"""Shared fixtures for the backend test suite.

Every test drives the HTTP API and asserts on the response and on database
state. ``db`` truncates every app table before each test, so this suite must
only ever point at a disposable database.
"""

import uuid
from collections.abc import Iterator

import json
from dataclasses import dataclass

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.ai import FakeAI, get_ai
from app.config import Settings, get_settings
from app.connectors.fake import FakeConnector
from app.db import build_engine, build_session_factory, get_session
from app.main import app
from app.repo import (            
    CONVERSATION_PLACEHOLDER_TITLE,
    ConversationRecord,
    TenantRecord,
    UserRecord,
    ensure_platform_admin,
    ensure_tenant,
    ensure_user,
    get_conversation,
    get_tenant,
    get_user_for_identity,
)

from app.connectors import SUPPORTED_ENGINE, get_connector_factory
from app.errors import AppError



_TABLES = (
    "tenants",
    "users",
    "data_sources",
    "model_settings",
    "tenant_settings",
    "sl_tables",
    "sl_columns",
    "sl_relationships",
    "kpis",
    "kpi_inputs",
    "kpi_rules",
    "conversations",
    "messages",
    "query_log",
    "datasets",
    "charts",
    "dashboards",
    "dashboard_items",
)

_PIPELINE_FIELDS = {
    "engine": "Google BigQuery",
    "method": "Local Google sign-in",
    "project_id": "demo-project",
    "dataset": "demo_dataset",
}
_PIPELINE_STRUCTURE = {
    "tables": [
        {"name": "dim_vendor", "columns": ["vendor_id", "vendor_name", "country"]},
        {
            "name": "fact_monthly_po",
            "columns": ["vendor_id", "month", "po_units", "promised_date", "delivered_date"],
        },
        {"name": "fact_monthly_forecast", "columns": ["vendor_id", "month", "forecast_units"]},
    ]
}


@dataclass(frozen=True)
class PipelineSeed:
    tenant: TenantRecord
    user: UserRecord
    conversation: ConversationRecord


def seed_pipeline(
    db: Session,
    settings: Settings,
    *,
    name: str = "Pipeline Foods",
    connected: bool = True,
    model_status: str = "working",
    structure: dict | None = None,
) -> PipelineSeed:
    """A Tenant ready to ask: connected Data Source, working model, one Conversation."""
    tenant_id = make_tenant(db, name)
    user_id = make_user(db, tenant_id, "user")
    db.execute(
        text(
            """
            insert into data_sources
                (tenant_id, engine, method, fields, status, last_structure)
            values
                (:tenant_id, 'Google BigQuery', 'Local Google sign-in',
                 cast(:fields as jsonb), :status, cast(:structure as jsonb))
            """
        ),
        {
            "tenant_id": tenant_id,
            "fields": json.dumps(_PIPELINE_FIELDS),
            "status": "connected" if connected else "not_connected",
            "structure": json.dumps(
                _PIPELINE_STRUCTURE if structure is None else structure
            ),
        },
    )
    db.execute(
        text(
            """
            insert into model_settings
                (tenant_id, provider, model_name, address, api_key_encrypted, status)
            values (:tenant_id, 'gemini', 'gemini-2.0-flash', '', :key, :status)
            """
        ),
        {
            "tenant_id": tenant_id,
            "key": Fernet(settings.encryption_key.encode()).encrypt(b"sk-test").decode(),
            "status": model_status,
        },
    )
    conversation_id = db.execute(
        text(
            """
            insert into conversations (tenant_id, user_id, title)
            values (:tenant_id, :user_id, :title)
            returning id
            """
        ),
        {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "title": CONVERSATION_PLACEHOLDER_TITLE,
        },
    ).scalar_one()
    db.commit()
    return PipelineSeed(
        tenant=get_tenant(db, tenant_id),
        user=get_user_for_identity(db, user_id),
        conversation=get_conversation(db, tenant_id, conversation_id, user_id),
    )

def seed_connected_source(
    db: Session, name: str = "Northwind Foods"
) -> uuid.UUID:
    """A Tenant with a connected Data Source storing the fake connector's structure."""
    tenant_id = make_tenant(db, name)
    db.execute(
        text(
            """
            insert into data_sources
                (tenant_id, engine, method, fields, status, last_structure)
            values
                (:tenant_id, 'Google BigQuery', 'Local Google sign-in',
                 '{}'::jsonb, 'connected', cast(:structure as jsonb))
            """
        ),
        {"tenant_id": tenant_id, "structure": json.dumps(_PIPELINE_STRUCTURE)},
    )
    db.commit()
    return tenant_id

@pytest.fixture(scope="session")
def settings() -> Settings:
    """Test settings: the test database, throwaway secrets, test-mode sign-in."""
    real = get_settings()
    if not real.test_database_url:
        raise RuntimeError("TEST_DATABASE_URL is not set; the test suite requires a separate test database.")
    if real.test_database_url == real.database_url:
        raise RuntimeError(
            "TEST_DATABASE_URL equals DATABASE_URL; the test suite must never touch the development database."
        )
    return real.model_copy(
        update={
            "database_url": real.test_database_url,
            "jwt_secret": "test-jwt-secret-0123456789abcdef",
            "encryption_key": Fernet.generate_key().decode(),
            "test_mode_login": True,
            "environment": "test",
        }
    )


@pytest.fixture(scope="session")
def test_engine(settings: Settings) -> Iterator[Engine]:
    engine = build_engine(settings.test_database_url)
    yield engine
    engine.dispose()


@pytest.fixture()
def db(test_engine: Engine) -> Iterator[Session]:
    """A session on the test database, with empty tables, closed after the test."""
    with build_session_factory(test_engine)() as session:
        session.execute(
            text(f"TRUNCATE {', '.join(_TABLES)} RESTART IDENTITY CASCADE")
        )
        session.commit()
        yield session


@pytest.fixture()
def fake_connector() -> FakeConnector:
    return FakeConnector()


@pytest.fixture()
def fake_ai() -> FakeAI:
    return FakeAI()


@pytest.fixture()
def client(
    settings: Settings,
    db: Session,
    fake_ai: FakeAI,
    fake_connector: FakeConnector,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    """The app with its real edges replaced by test doubles and the test database."""
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_session] = lambda: db
    app.dependency_overrides[get_ai] = lambda: fake_ai
    def fake_factory(fields: dict[str, str]) -> FakeConnector:
        # Same boundary as the real build_connector. Without this the fake
        # ignores its argument and a broken pipeline still looks green.
        if fields.get("engine", "").strip() != SUPPORTED_ENGINE:
            raise AppError("unknown_engine", "This engine is not available yet.", 400)
        return fake_connector

    app.dependency_overrides[get_connector_factory] = lambda: fake_factory

    # Crypto reads get_settings() directly, not through FastAPI, so the
    # dependency override above does not reach it. Bind it to the test key.
    monkeypatch.setattr("app.crypto.get_settings", lambda: settings)

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def make_tenant(db: Session, name: str = "Northwind Foods") -> uuid.UUID:
    """Insert an active Tenant and return its id."""
    tenant_id = ensure_tenant(db, name)
    db.commit()
    return tenant_id
def make_user(
    db: Session,
    tenant_id: uuid.UUID,
    role: str = "user",
    email: str | None = None,
    status: str = "active",
    full_name: str | None = None,
) -> uuid.UUID:
    """Insert a User in a Tenant, optionally deactivated, and return its id."""
    email = email or f"{role}@northwind.test"
    if full_name is None:
        full_name = email.split("@")[0].replace(".", " ").replace("_", " ").title()
    user_id = ensure_user(db, tenant_id, full_name, email, role)
    if status != "active":
        db.execute(
            text("update users set status = :status where id = :user_id"),
            {"status": status, "user_id": user_id},
        )
    db.commit()
    return user_id
def make_platform_admin(
    db: Session,
    email: str = "platform@chattics.test",
    status: str = "active",
) -> uuid.UUID:
    """Insert a Platform Admin with no Tenant and return its id."""
    user_id = ensure_platform_admin(db, "Platform Admin", email)
    if status != "active":
        db.execute(
            text("update users set status = :status where id = :user_id"),
            {"status": status, "user_id": user_id},
        )
    db.commit()
    return user_id


def signin(client: TestClient, tenant: uuid.UUID | str, email: str) -> str:
    """POST /api/auth/sign-in, assert success, return the token."""
    response = client.post(
        "/api/auth/sign-in",
        json={"tenant": str(tenant), "email": email},
    )
    assert response.status_code == 200, response.text
    token = response.json()["token"]
    assert token
    return token


def signin_as(db: Session, client: TestClient, user_id: uuid.UUID) -> str:
    """Sign in as an existing User row, choosing Platform for a Platform Admin."""
    row = db.execute(
        text("select tenant_id, email, role from users where id = :user_id"),
        {"user_id": user_id},
    ).mappings().one()
    selector = "platform" if row["role"] == "platform_admin" else row["tenant_id"]
    return signin(client, selector, row["email"])


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def set_selected_tenant(
    client: TestClient, token: str, tenant_id: uuid.UUID
) -> dict:
    """PUT /api/context/tenant, assert success, return the new context."""
    response = client.put(
        "/api/context/tenant",
        json={"tenant_id": str(tenant_id)},
        headers=auth(token),
    )
    assert response.status_code == 200, response.text
    return response.json()