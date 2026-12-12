"""Build the AI model target from a Tenant's saved settings."""

from uuid import UUID

from sqlalchemy.orm import Session

from app.ai import ModelTarget
from app.crypto import decrypt
from app.repo import get_model_settings


def model_target(session: Session, tenant_id: UUID) -> ModelTarget | None:
    """The Tenant's ready model, or None when it is not set or not working."""
    model = get_model_settings(session, tenant_id)
    if (
        model is None
        or model.status != "working"
        or not model.provider
        or not model.model_name
        or not model.api_key_encrypted
    ):
        return None
    return ModelTarget(
        provider=model.provider,
        model_name=model.model_name,
        address=model.address or "",
        api_key=decrypt(model.api_key_encrypted),
    )
