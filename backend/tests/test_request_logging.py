"""Per-request logging: method, path, status, duration, User and Tenant.

Driven through the HTTP seam like every other test; the log line is the
observable behaviour.
"""

import logging
import re

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.conftest import (
    auth,
    make_platform_admin,
    make_tenant,
    make_user,
    signin,
)

_LOG_NAME = "app.middleware"
_LINE = re.compile(
    r"^(?P<method>[A-Z]+) (?P<path>\S+) -> (?P<status>\d{3}) "
    r"\((?P<duration>\d+\.\d+) ms\) user=(?P<user>\S+) tenant=(?P<tenant>\S+)$"
)


def _lines(caplog: object) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == _LOG_NAME]


def _line_for(caplog: object, path: str) -> re.Match[str]:
    lines = [line for line in _lines(caplog) if f" {path} -> " in line]
    assert len(lines) == 1, lines
    match = _LINE.match(lines[0])
    assert match, lines[0]
    return match


def test_every_request_logs_one_line(client: TestClient, caplog: object) -> None:
    with caplog.at_level(logging.INFO, logger=_LOG_NAME):
        response = client.get("/api/health")

    assert response.status_code == 200
    match = _line_for(caplog, "/api/health")
    assert match["method"] == "GET"
    assert match["status"] == "200"
    assert match["user"] == "-"
    assert match["tenant"] == "-"


def test_line_carries_user_and_tenant_ids(
    client: TestClient, db: Session, caplog: object
) -> None:
    tenant_id = make_tenant(db)
    user_id = make_user(db, tenant_id)
    token = signin(client, tenant_id, "user@northwind.test")

    with caplog.at_level(logging.INFO, logger=_LOG_NAME):
        response = client.get("/api/context", headers=auth(token))

    assert response.status_code == 200
    match = _line_for(caplog, "/api/context")
    assert match["user"] == str(user_id)
    assert match["tenant"] == str(tenant_id)


def test_platform_admin_without_tenant_logs_no_tenant(
    client: TestClient, db: Session, caplog: object
) -> None:
    user_id = make_platform_admin(db)
    token = signin(client, "platform", "platform@chattics.test")

    with caplog.at_level(logging.INFO, logger=_LOG_NAME):
        response = client.get("/api/context", headers=auth(token))

    assert response.status_code == 200
    match = _line_for(caplog, "/api/context")
    assert match["user"] == str(user_id)
    assert match["tenant"] == "-"


def test_failed_request_logs_status(
    client: TestClient, caplog: object
) -> None:
    with caplog.at_level(logging.INFO, logger=_LOG_NAME):
        response = client.get("/api/context")

    assert response.status_code == 401
    match = _line_for(caplog, "/api/context")
    assert match["status"] == "401"
    assert match["user"] == "-"


def test_platform_admin_tenant_route_logs_the_target_tenant(
    client: TestClient, db: Session, caplog: object
) -> None:
    tenant_id = make_tenant(db)
    make_platform_admin(db)
    token = signin(client, "platform", "platform@chattics.test")

    with caplog.at_level(logging.INFO, logger=_LOG_NAME):
        response = client.get(f"/api/tenants/{tenant_id}", headers=auth(token))

    assert response.status_code == 200
    match = _line_for(caplog, f"/api/tenants/{tenant_id}")
    assert match["tenant"] == str(tenant_id)


def test_line_never_contains_token_email_or_body(
    client: TestClient, db: Session, caplog: object
) -> None:
    tenant_id = make_tenant(db)
    make_user(db, tenant_id)
    with caplog.at_level(logging.INFO, logger=_LOG_NAME):
        token = signin(client, tenant_id, "user@northwind.test")
        client.get(
            "/api/context",
            headers={**auth(token), "X-Ignored": "should-not-be-logged"},
        )

    text = "\n".join(_lines(caplog))
    assert token not in text
    assert "user@northwind.test" not in text
    assert "should-not-be-logged" not in text
