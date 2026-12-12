"""Ticket 19: Users screen rules at the HTTP seam.

Covers the two guards that stop a Tenant locking itself out (own role/status,
last active Tenant Admin) plus add, list, deactivate/reactivate and isolation.
"""

from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from tests.conftest import (
    auth,
    make_platform_admin,
    make_tenant,
    make_user,
    set_selected_tenant,
    signin,
)

_ADMIN = "admin@northwind.test"


def _seed_admin(
    client: TestClient, db: Session, name: str = "Northwind Foods", email: str = _ADMIN
) -> tuple[UUID, str]:
    tenant_id = make_tenant(db, name)
    make_user(db, tenant_id, "tenant_admin", email)
    return tenant_id, signin(client, tenant_id, email)


def _add(
    client: TestClient,
    token: str,
    email: str = "sam@northwind.test",
    role: str = "user",
    name: str = "Sam Lee",
):
    return client.post(
        "/api/users",
        json={"full_name": name, "email": email, "role": role},
        headers=auth(token),
    )


def _patch(client: TestClient, token: str, user_id, **changes):
    return client.patch(f"/api/users/{user_id}", json=changes, headers=auth(token))


def _one(db: Session, sql: str, **params):
    return db.execute(text(sql), params).one()


class TestAddUser:
    def test_add_user_creates_active_user_with_role(self, client, db):
        tenant_id, token = _seed_admin(client, db)

        response = _add(client, token)

        assert response.status_code == 201, response.text
        body = response.json()
        assert body["status"] == "active"
        assert body["role"] == "user"
        assert body["is_you"] is False
        assert "choosing this Tenant" in body["sign_in_reminder"]
        row = _one(
            db,
            "select tenant_id, status from users where id = :id",
            id=UUID(body["id"]),
        )
        assert row.tenant_id == tenant_id and row.status == "active"

    def test_duplicate_email_is_rejected_case_insensitively(self, client, db):
        tenant_id, token = _seed_admin(client, db)
        assert _add(client, token, email="sam@northwind.test").status_code == 201

        response = _add(client, token, email="SAM@NORTHWIND.TEST", name="Other Sam")

        assert response.status_code == 409
        body = response.json()["error"]
        assert body["code"] == "email_already_used"
        assert "email" in body["fields"]
        count = _one(
            db,
            "select count(*) as n from users where tenant_id = :t "
            "and lower(email) = 'sam@northwind.test'",
            t=tenant_id,
        ).n
        assert count == 1

    def test_same_email_allowed_in_a_different_tenant(self, client, db):
        _, token_a = _seed_admin(client, db)
        make_user(db, make_tenant(db, "Contoso"), "user", "sam@northwind.test")

        response = _add(client, token_a)

        assert response.status_code == 201, response.text

    def test_platform_admin_role_cannot_be_created(self, client, db):
        tenant_id, token = _seed_admin(client, db)

        response = _add(client, token, role="platform_admin")

        assert response.status_code == 422
        assert _one(
            db, "select count(*) as n from users where tenant_id = :t", t=tenant_id
        ).n == 1

    def test_invalid_email_is_rejected(self, client, db):
        tenant_id, token = _seed_admin(client, db)

        response = _add(client, token, email="not-an-email")

        assert response.status_code == 422
        assert response.json()["error"]["fields"]["email"]
        assert _one(
            db, "select count(*) as n from users where tenant_id = :t", t=tenant_id
        ).n == 1


class TestListUsers:
    def test_list_marks_the_caller(self, client, db):
        _, token = _seed_admin(client, db)
        _add(client, token)

        response = client.get("/api/users", headers=auth(token))

        assert response.status_code == 200
        you = [u for u in response.json() if u["is_you"]]
        assert len(you) == 1 and you[0]["email"] == _ADMIN

    def test_search_matches_name_or_email(self, client, db):
        _, token = _seed_admin(client, db)
        _add(client, token, name="Sam Lee", email="sam@northwind.test")

        def emails(search: str) -> set[str]:
            response = client.get(
                "/api/users", params={"search": search}, headers=auth(token)
            )
            assert response.status_code == 200
            return {u["email"] for u in response.json()}

        assert "sam@northwind.test" in emails("sam")
        assert "sam@northwind.test" in emails("sam@")
        assert "sam@northwind.test" not in emails("zzz")

    def test_role_and_status_filters(self, client, db):
        tenant_id, token = _seed_admin(client, db)
        _add(client, token)
        make_user(db, tenant_id, "user", "gone@northwind.test", status="deactivated")

        def emails(**params):
            response = client.get("/api/users", params=params, headers=auth(token))
            assert response.status_code == 200
            return {u["email"] for u in response.json()}

        assert emails(role="tenant_admin") == {_ADMIN}
        assert "gone@northwind.test" in emails(status="deactivated")
        assert "gone@northwind.test" not in emails(status="active")
        assert emails(role="all", status="all") == {
            _ADMIN, "sam@northwind.test", "gone@northwind.test"
        }

    def test_only_this_tenants_users_are_listed(self, client, db):
        _, token = _seed_admin(client, db)
        other_tenant = make_tenant(db, "Contoso")
        make_user(db, other_tenant, "user", "outsider@contoso.test")

        response = client.get("/api/users", headers=auth(token))

        assert response.status_code == 200
        emails = {u["email"] for u in response.json()}
        assert "outsider@contoso.test" not in emails
        assert _ADMIN in emails


class TestDeactivateReactivate:
    def test_deactivated_user_cannot_sign_in(self, client, db):
        tenant_id, token = _seed_admin(client, db)
        user_id = UUID(_add(client, token, email="sam@northwind.test").json()["id"])

        assert _patch(client, token, user_id, status="deactivated").status_code == 200

        response = client.post(
            "/api/auth/sign-in",
            json={"tenant": str(tenant_id), "email": "sam@northwind.test"},
        )
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "user_deactivated"

    def test_deactivation_keeps_all_their_data(self, client, db):
        tenant_id, token = _seed_admin(client, db)
        user_id = UUID(_add(client, token, email="sam@northwind.test").json()["id"])
        params = {"t": tenant_id, "u": user_id}
        for sql in (
            "insert into conversations (tenant_id, user_id, title) "
            "values (:t, :u, 'Kept')",
            "insert into datasets "
            "(tenant_id, user_id, name, question, query_template, query_text, "
            "period_days) values (:t, :u, 'Kept', 'Kept?', 'select 1', 'select 1', 1)",
            "insert into charts (tenant_id, user_id, dataset_id, name, chart_config) "
            "select :t, :u, id, 'Kept', '{}'::jsonb from datasets where user_id = :u",
            "insert into dashboards (tenant_id, user_id, name) "
            "values (:t, :u, 'Kept')",
        ):
            db.execute(text(sql), params)
        db.commit()

        assert _patch(client, token, user_id, status="deactivated").status_code == 200

        for table in ("conversations", "datasets", "charts", "dashboards"):
            assert _one(
                db,
                f"select count(*) as n from {table} where user_id = :u", u=user_id
            ).n == 1, table
        assert _one(
            db, "select status from users where id = :u", u=user_id
        ).status == "deactivated"

    def test_reactivation_restores_sign_in(self, client, db):
        tenant_id, token = _seed_admin(client, db)
        user_id = UUID(_add(client, token, email="sam@northwind.test").json()["id"])
        _patch(client, token, user_id, status="deactivated")

        response = _patch(client, token, user_id, status="active")

        assert response.status_code == 200
        new_token = signin(client, tenant_id, "sam@northwind.test")
        assert new_token


class TestSelfProtection:
    def test_admin_cannot_change_own_role(self, client, db):
        _, token = _seed_admin(client, db)
        me = client.get("/api/users", headers=auth(token)).json()[0]

        response = _patch(client, token, UUID(me["id"]), role="user")

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "cannot_change_own_access"
        assert _one(db, "select role from users where id = :u", u=UUID(me["id"])).role \
            == "tenant_admin"

    def test_admin_cannot_change_own_status(self, client, db):
        _, token = _seed_admin(client, db)
        me = client.get("/api/users", headers=auth(token)).json()[0]

        response = _patch(client, token, UUID(me["id"]), status="deactivated")

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "cannot_change_own_access"
        assert _one(db, "select status from users where id = :u", u=UUID(me["id"])).status \
            == "active"

    def test_cannot_deactivate_the_last_active_tenant_admin(self, client, db):
        tenant_id, _ = _seed_admin(client, db)
        make_platform_admin(db)
        platform = signin(client, "platform", "platform@chattics.test")
        set_selected_tenant(client, platform, tenant_id)
        admin_id = _one(
            db, "select id from users where tenant_id = :t and role = 'tenant_admin'",
            t=tenant_id,
        ).id

        response = _patch(client, platform, admin_id, status="deactivated")

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "last_tenant_admin"
        assert _one(db, "select status from users where id = :u", u=admin_id).status \
            == "active"

    def test_cannot_demote_the_last_active_tenant_admin(self, client, db):
        tenant_id, _ = _seed_admin(client, db)
        make_platform_admin(db)
        platform = signin(client, "platform", "platform@chattics.test")
        set_selected_tenant(client, platform, tenant_id)
        admin_id = _one(
            db, "select id from users where tenant_id = :t and role = 'tenant_admin'",
            t=tenant_id,
        ).id

        response = _patch(client, platform, admin_id, role="user")

        assert response.status_code == 409
        assert response.json()["error"]["code"] == "last_tenant_admin"
        assert _one(db, "select role from users where id = :u", u=admin_id).role \
            == "tenant_admin"

    def test_other_admins_may_be_deactivated_or_demoted(self, client, db):
        tenant_id, token = _seed_admin(client, db)
        second_id = UUID(_add(client, token, email="other@northwind.test",
                             role="tenant_admin").json()["id"])

        assert _patch(client, token, second_id, status="deactivated").status_code == 200

        assert _one(db, "select status from users where id = :u", u=second_id).status \
            == "deactivated"
        assert _one(
            db,
            "select count(*) as n from users where tenant_id = :t "
            "and role = 'tenant_admin' and status = 'active'",
            t=tenant_id,
        ).n == 1


class TestPermissions:
    def test_user_cannot_use_user_management(self, client, db):
        tenant_id, _ = _seed_admin(client, db)
        make_user(db, tenant_id, "user", "sam@northwind.test")
        token = signin(client, tenant_id, "sam@northwind.test")
        target = _one(
            db, "select id from users where tenant_id = :t and role = 'tenant_admin'",
            t=tenant_id,
        ).id

        assert client.get("/api/users", headers=auth(token)).status_code == 403
        assert _add(client, token).status_code == 403
        assert _patch(client, token, target, status="deactivated").status_code == 403
        assert _one(db, "select status from users where id = :u", u=target).status \
            == "active"
        assert _one(
            db, "select count(*) as n from users where tenant_id = :t", t=tenant_id
        ).n == 2

    def test_cannot_edit_another_tenants_user(self, client, db):
        _, token = _seed_admin(client, db)
        outsider_id = make_user(
            db, make_tenant(db, "Contoso"), "user", "outsider@contoso.test"
        )

        response = _patch(client, token, outsider_id, status="deactivated")

        assert response.status_code == 404
        assert response.json()["error"]["code"] == "not_found"
        assert _one(
            db, "select status from users where id = :u", u=outsider_id
        ).status == "active"

    def test_platform_admin_uses_selected_tenant(self, client, db):
        tenant_a = make_tenant(db, "Northwind Foods")
        tenant_b = make_tenant(db, "Contoso")
        make_platform_admin(db)
        token = signin(client, "platform", "platform@chattics.test")
        set_selected_tenant(client, token, tenant_a)

        response = _add(client, token, email="sam@northwind.test")

        assert response.status_code == 201, response.text
        row = _one(
            db, "select tenant_id from users where email = 'sam@northwind.test'"
        )
        assert row.tenant_id == tenant_a
        assert _one(
            db, "select count(*) as n from users where tenant_id = :t", t=tenant_b
        ).n == 0


