"""Users: a Tenant Admin manages the Tenant's Users.

Every query lives in ``app.repo``; this module only applies the HTTP rules:
email uniqueness, self-protection and the last-active-admin guard.
"""

import re
from typing import Literal, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import get_tenant_context, require_tenant_admin
from app.db import get_session
from app.errors import AppError
from app.repo import (
    TenantRecord,
    UserRecord,
    UserSummary,
    count_active_tenant_admins,
    create_user,
    email_taken_in_tenant,
    get_user_summary,
    list_users_for_tenant,
    update_user,
)

router = APIRouter(prefix="/api/users", tags=["users"])

UserRole = Literal["user", "tenant_admin"]
UserStatus = Literal["active", "deactivated"]
RoleFilter = Literal["all", "tenant_admin", "user"]
StatusFilter = Literal["all", "active", "deactivated"]

_EMAIL_SHAPE = re.compile(r"^[^@\s]+@[^@\s]+$")
_NAME_REQUIRED = "Enter the User's full name."
_EMAIL_REQUIRED = "Enter an email, like name@company.com."
_EMAIL_TAKEN = "That email already belongs to another User in this Tenant."
_SIGN_IN_REMINDER = (
    "They sign in by choosing this Tenant and typing this email. "
    "No password is needed in test mode."
)


class TenantUserResponse(BaseModel):
    id: UUID
    full_name: str
    email: str
    role: UserRole
    status: UserStatus
    is_you: bool


class TenantUserCreateResponse(TenantUserResponse):
    sign_in_reminder: str


class TenantUserCreateRequest(BaseModel):
    full_name: str = ""
    email: str = ""
    role: UserRole


class TenantUserUpdateRequest(BaseModel):
    full_name: str | None = None
    role: UserRole | None = None
    status: UserStatus | None = None


def _invalid(fields: dict[str, str]) -> AppError:
    return AppError(
        "validation_error",
        "Some fields need your attention.",
        422,
        fields=fields,
    )


def _not_found() -> AppError:
    return AppError("not_found", "This User could not be found.", 404)


def _email_taken() -> AppError:
    return AppError(
        "email_already_used",
        _EMAIL_TAKEN,
        409,
        fields={"email": _EMAIL_TAKEN},
    )


def _cannot_change_own_access() -> AppError:
    return AppError(
        "cannot_change_own_access",
        "You cannot change your own role or status.",
        409,
    )


def _last_tenant_admin() -> AppError:
    return AppError(
        "last_tenant_admin",
        "This Tenant must keep at least one active Tenant Admin.",
        409,
    )


def _user_response(user: UserSummary, viewer_id: UUID) -> TenantUserResponse:
    return TenantUserResponse(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        role=cast(UserRole, user.role),
        status=cast(UserStatus, user.status),
        is_you=user.id == viewer_id,
    )


def _validate_new(payload: TenantUserCreateRequest) -> tuple[str, str, str]:
    fields: dict[str, str] = {}
    full_name = payload.full_name.strip()
    if not full_name:
        fields["full_name"] = _NAME_REQUIRED

    email = payload.email.strip().lower()
    if not email or not _EMAIL_SHAPE.match(email):
        fields["email"] = _EMAIL_REQUIRED

    if fields:
        raise _invalid(fields)
    return full_name, email, payload.role


def _validate_changes(payload: TenantUserUpdateRequest) -> str | None:
    if payload.full_name is None:
        return None
    full_name = payload.full_name.strip()
    if not full_name:
        raise _invalid({"full_name": _NAME_REQUIRED})
    return full_name


@router.get("", response_model=list[TenantUserResponse])
def list_users(
    search: str | None = Query(default=None),
    role: RoleFilter = Query(default="all"),
    status_filter: StatusFilter = Query(default="all", alias="status"),
    identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> list[TenantUserResponse]:
    users = list_users_for_tenant(
        session, tenant.id, search, role, status_filter
    )
    return [_user_response(user, identity.id) for user in users]


@router.post("", response_model=TenantUserCreateResponse, status_code=201)
def add_user(
    payload: TenantUserCreateRequest,
    identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> TenantUserCreateResponse:
    full_name, email, role = _validate_new(payload)

    if email_taken_in_tenant(session, tenant.id, email):
        raise _email_taken()

    try:
        user = create_user(session, tenant.id, full_name, email, role)
        session.commit()
    except IntegrityError:
        # Covers the race where two requests pass the check together.
        session.rollback()
        raise _email_taken() from None

    return TenantUserCreateResponse(
        **_user_response(user, identity.id).model_dump(),
        sign_in_reminder=_SIGN_IN_REMINDER,
    )


@router.patch("/{user_id}", response_model=TenantUserResponse)
def edit_user(
    user_id: UUID,
    payload: TenantUserUpdateRequest,
    identity: UserRecord = Depends(require_tenant_admin),
    tenant: TenantRecord = Depends(get_tenant_context),
    session: Session = Depends(get_session),
) -> TenantUserResponse:
    target = get_user_summary(session, tenant.id, user_id)
    if target is None:
        raise _not_found()

    full_name = _validate_changes(payload)

    if user_id == identity.id:
        if payload.role is not None and payload.role != target.role:
            raise _cannot_change_own_access()
        if payload.status is not None and payload.status != target.status:
            raise _cannot_change_own_access()

    removes_admin = (
        target.role == "tenant_admin"
        and target.status == "active"
        and (
            (payload.role is not None and payload.role != "tenant_admin")
            or (payload.status is not None and payload.status != "active")
        )
    )
    if removes_admin and count_active_tenant_admins(session, tenant.id) <= 1:
        raise _last_tenant_admin()

    update_user(
        session,
        tenant.id,
        user_id,
        full_name=full_name,
        role=payload.role,
        status=payload.status,
    )
    session.commit()

    updated = get_user_summary(session, tenant.id, user_id)
    if updated is None:
        raise _not_found()
    return _user_response(updated, identity.id)