"""The Model settings card through the HTTP seam, using the fake AI."""

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import text

from tests.conftest import (
    auth,
    make_platform_admin,
    make_tenant,
    make_user,
    set_selected_tenant,
    signin_as,
)

_MODEL = {
    "provider": "gemini",
    "model_name": "gemini-2.5-flash",
    "address": "",
    "api_key": "sk-very-secret",
}
_OTHER = {
    "provider": "other",
    "model_name": "llama-3.1-70b",
    "address": "https://llm.example.test/v1",
    "api_key": "sk-other-secret",
}


def _token(client, db, tenant, email="maria@northwind.test"):
    user_id = make_user(db, tenant, "tenant_admin", email)
    return signin_as(db, client, user_id)


def _test(client, token, body=None):
    return client.post(
        "/api/model-settings/test",
        json=body or _MODEL,
        headers=auth(token),
    )


def _save(client, token, body=None):
    return client.put(
        "/api/model-settings",
        json=body or _MODEL,
        headers=auth(token),
    )


def _get(client, token):
    return client.get("/api/model-settings", headers=auth(token))


def _save_model(client, token, body=None):
    tested = _test(client, token, body)
    assert tested.status_code == 200, tested.text
    saved = _save(client, token, body)
    assert saved.status_code == 200, saved.text
    return saved


def _ciphertext(db, tenant_id):
    return db.execute(
        text(
            "select api_key_encrypted from model_settings "
            "where tenant_id = :tenant_id"
        ),
        {"tenant_id": tenant_id},
    ).scalar_one()


def _decrypt(settings, ciphertext):
    return (
        Fernet(settings.encryption_key.encode())
        .decrypt(ciphertext.encode())
        .decode()
    )


# 1. Secrets never leave the backend


def test_get_never_returns_the_key_or_its_ciphertext(client, db):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)
    _save_model(client, token)
    ciphertext = _ciphertext(db, tenant)

    response = _get(client, token)

    assert response.status_code == 200
    assert response.json()["key_saved"] is True
    assert "sk-very-secret" not in response.text
    assert ciphertext not in response.text


def test_key_is_encrypted_at_rest(client, db, settings):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)
    _save_model(client, token)

    ciphertext = _ciphertext(db, tenant)

    assert ciphertext != "sk-very-secret"
    assert _decrypt(settings, ciphertext) == "sk-very-secret"


def test_errors_never_contain_the_key(client, db, fake_ai, caplog):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)
    fake_ai.fail_test_with = "provider_unreachable"

    response = _test(client, token, _MODEL | {"api_key": "sk-leak-me-not"})

    assert response.status_code == 200
    assert "sk-leak-me-not" not in response.text
    assert "sk-leak-me-not" not in caplog.text


# 2. Write-only edit rules


def test_edit_with_empty_key_keeps_the_saved_key(client, db, settings):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)
    _save_model(client, token)
    before = _ciphertext(db, tenant)

    _save_model(
        client,
        token,
        _MODEL | {"model_name": "gemini-2.5-pro", "api_key": ""},
    )

    after = _ciphertext(db, tenant)
    assert _decrypt(settings, after) == "sk-very-secret"
    assert _get(client, token).json()["key_saved"] is True


def test_replacing_the_key_changes_the_ciphertext(client, db, settings):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)
    _save_model(client, token)
    before = _ciphertext(db, tenant)

    _save_model(client, token, _MODEL | {"api_key": "sk-new-secret"})

    after = _ciphertext(db, tenant)
    assert after != before
    assert _decrypt(settings, after) == "sk-new-secret"


# 3. The test-before-save rule


def test_save_without_test_is_rejected(client, db):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)

    response = _save(client, token)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "test_required"
    assert _get(client, token).json()["status"] == "not_set"


def test_save_after_passing_test_succeeds(client, db):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)

    body = _save_model(client, token).json()

    assert body["status"] == "working"
    assert body["tested_at"] is not None


@pytest.mark.parametrize(
    "changed",
    [
        {"provider": "openai", "model_name": "gpt-4o"},
        {"model_name": "another-model"},
        {"api_key": "sk-changed"},
    ],
)
def test_editing_a_field_after_test_invalidates_save(client, db, changed):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)
    _test(client, token)

    response = _save(client, token, _MODEL | changed)

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "test_required"


def test_editing_the_address_after_test_invalidates_save(client, db):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)
    _test(client, token, _OTHER)

    response = _save(
        client,
        token,
        _OTHER | {"address": "https://other.example.test/v1"},
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "test_required"


def test_test_without_saved_or_given_key_is_rejected(client, db):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)

    response = _test(client, token, _MODEL | {"api_key": ""})

    assert response.status_code == 400
    assert response.json()["error"]["message"] == "Enter an API key first."


# 4. What the test sends


def test_test_model_sends_only_hello(client, db, fake_ai):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)

    _test(client, token)

    assert fake_ai.messages == ["hello"]


def test_test_model_returns_latency_and_checks(client, db):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)

    body = _test(client, token).json()

    assert [item["key"] for item in body["checklist"]] == [
        "reached_provider",
        "key_accepted",
        "model_answered",
    ]
    assert all(item["passed"] for item in body["checklist"])
    assert body["duration_ms"] >= 0
    assert "No Tenant data was sent" in body["message"]
    assert body["error"] is None


# 5. Validation and roles


def test_other_provider_requires_an_address(client, db):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)

    response = _test(client, token, _OTHER | {"address": ""})

    assert response.status_code == 400
    assert response.json()["error"]["fields"]["address"]
    assert _test(client, token, _MODEL | {"address": ""}).status_code == 200


def test_unknown_provider_is_rejected(client, db, fake_ai):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)

    response = _test(client, token, _MODEL | {"provider": "mystery"})

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "unknown_provider"
    assert fake_ai.messages == []


@pytest.mark.parametrize(
    "code,message",
    [
        ("unknown_model", "The provider does not recognise that model name."),
        ("key_rejected", "The provider rejected the API key."),
        (
            "provider_unreachable",
            "Could not reach the provider. Check the address.",
        ),
    ],
)
def test_provider_failure_messages_are_plain(
    client, db, fake_ai, code, message
):
    tenant = make_tenant(db)
    token = _token(client, db, tenant)
    fake_ai.fail_test_with = code

    response = _test(client, token)

    assert response.status_code == 200
    assert response.json()["error"] == {"code": code, "message": message}
    assert "sk-very-secret" not in response.text


def test_only_tenant_admin_can_use_model_settings(client, db):
    tenant = make_tenant(db)
    user_id = make_user(db, tenant, "user", "omar@northwind.test")
    user_token = signin_as(db, client, user_id)

    assert _get(client, user_token).status_code == 403

    admin_id = make_platform_admin(db)
    admin_token = signin_as(db, client, admin_id)
    no_selection = _get(client, admin_token)
    assert no_selection.status_code == 409
    assert no_selection.json()["error"]["code"] == "no_selected_tenant"

    set_selected_tenant(client, admin_token, tenant)
    assert _get(client, admin_token).status_code == 200


def test_settings_are_isolated_per_tenant(client, db):
    tenant_a = make_tenant(db, "Northwind Foods")
    tenant_b = make_tenant(db, "Contoso")
    token_a = _token(client, db, tenant_a, "maria@northwind.test")
    token_b = _token(client, db, tenant_b, "alex@contoso.test")

    _save_model(client, token_a, _MODEL)
    _save_model(client, token_b, _OTHER | {"api_key": "sk-b-secret"})
    b_ciphertext = _ciphertext(db, tenant_b)

    response = _get(client, token_a)

    body = response.json()
    assert body["provider"] == "gemini"
    assert body["model_name"] == _MODEL["model_name"]
    assert "sk-b-secret" not in response.text
    assert b_ciphertext not in response.text