"""The Tenant's AI model card: test first, then save.

The server owns the test-before-save rule. A passing test stores a fingerprint
of the canonical settings; saving recomputes it and refuses on any mismatch,
so the client cannot fake a test by sending a fingerprint of its own.
"""

import hashlib
from datetime import datetime
from typing import Literal, cast

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai import AI, SUPPORTED_PROVIDERS, get_ai
from app.auth import get_tenant_context, require_tenant_admin
from app.crypto import decrypt, encrypt
from app.db import get_session
from app.errors import AppError
from app.repo import (
    ModelSettingsRecord,
    TenantRecord,
    UserRecord,
    get_model_settings,
    record_model_settings_test,
    save_model_settings,
)

router = APIRouter(prefix="/api/model-settings", tags=["model-settings"])

ModelStatus = Literal["not_set", "working"]

_TEST_REQUIRED = "Test the model again before saving."
_PROVIDER_MESSAGE = "Choose one of the listed AI providers."
_MODEL_NAME_MESSAGE = "Enter the model name for this provider."
_ADDRESS_MESSAGE = "Enter the address of the OpenAI-compatible provider."
_API_KEY_MESSAGE = "Enter an API key first."


class ModelSettingsRequest(BaseModel):
    provider: str
    model_name: str = ""
    address: str = ""
    api_key: str = ""


class ModelSettingsResponse(BaseModel):
    provider: str | None
    model_name: str | None
    address: str | None
    status: ModelStatus
    tested_at: datetime | None
    key_saved: bool


class ModelChecklistItemResponse(BaseModel):
    key: str
    label: str
    passed: bool


class ModelTestErrorResponse(BaseModel):
    code: str
    message: str


class ModelTestResponse(BaseModel):
    checklist: list[ModelChecklistItemResponse]
    duration_ms: int
    message: str
    error: ModelTestErrorResponse | None


def _fingerprint(target) -> str:
    """sha256(provider | model_name | address | sha256(effective_key))."""
    key_hash = hashlib.sha256(target.api_key.encode("utf-8")).hexdigest()
    material = "|".join(
        (target.provider, target.model_name, target.address, key_hash)
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


def _resolve_target(
    body: ModelSettingsRequest,
    saved: ModelSettingsRecord | None,
):
    """Validate the form and pick the key that will actually be used."""
    from app.ai import ModelTarget

    provider = body.provider.strip().lower()
    if provider not in SUPPORTED_PROVIDERS:
        raise AppError(
            "unknown_provider", _PROVIDER_MESSAGE, 400,
            {"provider": _PROVIDER_MESSAGE},
        )

    model_name = body.model_name.strip()
    if not model_name:
        raise AppError(
            "model_name_required", _MODEL_NAME_MESSAGE, 400,
            {"model_name": _MODEL_NAME_MESSAGE},
        )

    # The address is only meaningful for an OpenAI-compatible provider.
    address = body.address.strip() if provider == "other" else ""
    if provider == "other" and not address:
        raise AppError(
            "address_required", _ADDRESS_MESSAGE, 400,
            {"address": _ADDRESS_MESSAGE},
        )

    api_key = body.api_key.strip()
    if not api_key:
        if saved is None or not saved.api_key_encrypted:
            raise AppError(
                "api_key_required", _API_KEY_MESSAGE, 400,
                {"api_key": _API_KEY_MESSAGE},
            )
        api_key = decrypt(saved.api_key_encrypted)

    return ModelTarget(
        provider=provider,
        model_name=model_name,
        address=address,
        api_key=api_key,
    )


def _settings_response(
    record: ModelSettingsRecord | None,
) -> ModelSettingsResponse:
    if record is None:
        return ModelSettingsResponse(
            provider=None,
            model_name=None,
            address=None,
            status="not_set",
            tested_at=None,
            key_saved=False,
        )
    return ModelSettingsResponse(
        provider=record.provider,
        model_name=record.model_name,
        address=record.address,
        status=cast(ModelStatus, record.status),
        tested_at=record.tested_at,
        key_saved=bool(record.api_key_encrypted),
    )


def _test_response(result) -> ModelTestResponse:
    return ModelTestResponse(
        checklist=[
            ModelChecklistItemResponse(
                key=item.key, label=item.label, passed=item.passed
            )
            for item in result.checklist
        ],
        duration_ms=result.duration_ms,
        message=result.message,
        error=(
            ModelTestErrorResponse(
                code=result.error.code, message=result.error.message
            )
            if result.error is not None
            else None
        ),
    )


@router.get("", response_model=ModelSettingsResponse)
def read_model_settings(
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> ModelSettingsResponse:
    return _settings_response(get_model_settings(session, tenant.id))


@router.post("/test", response_model=ModelTestResponse)
def test_model(
    body: ModelSettingsRequest,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
    ai: AI = Depends(get_ai),
) -> ModelTestResponse:
    saved = get_model_settings(session, tenant.id)
    target = _resolve_target(body, saved)

    result = ai.test_model(target)
    if result.error is None:
        try:
            record_model_settings_test(
                session, tenant.id, fingerprint=_fingerprint(target)
            )
            session.commit()
        except Exception:
            session.rollback()
            raise
    return _test_response(result)


@router.put("", response_model=ModelSettingsResponse)
def save_model_settings_endpoint(
    body: ModelSettingsRequest,
    _identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> ModelSettingsResponse:
    saved = get_model_settings(session, tenant.id)
    target = _resolve_target(body, saved)

    # An empty key keeps the saved ciphertext; a real one is encrypted now.
    new_ciphertext = encrypt(target.api_key) if body.api_key.strip() else None

    try:
        matched = save_model_settings(
            session,
            tenant.id,
            provider=target.provider,
            model_name=target.model_name,
            address=target.address,
            api_key_encrypted=new_ciphertext,
            fingerprint=_fingerprint(target),
        )
    except Exception:
        session.rollback()
        raise

    if not matched:
        raise AppError("test_required", _TEST_REQUIRED, 409)
    session.commit()

    return _settings_response(get_model_settings(session, tenant.id))