"""The signed-in user, the users an admin manages, and the activity log."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth import CurrentUser, default_name, identify, require_admin, require_member
from app.core.config import settings
from app.core.database import get_db
from app.models.user import ROLES, User
from app.schemas.api import CamelModel
from app.services.activity import list_entries, record

router = APIRouter()


def user_to_dict(user: User) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "active": user.active,
        # Always an admin: set by STUDIO_ADMIN_EMAILS on the server, so it cannot change here.
        "locked": user.email in settings.admin_emails,
        "createdAt": user.created_at.isoformat() if user.created_at else None,
        "lastSeenAt": user.last_seen_at.isoformat() if user.last_seen_at else None,
        "addedBy": user.added_by,
    }


@router.get("/me")
def me(user: CurrentUser = Depends(identify)) -> dict[str, Any]:
    """Who is signed in, even before they have a role, so the Studio can say what to do next."""
    return {
        "email": user.email,
        "name": user.name,
        "role": user.role if user.active else None,
        "active": user.active,
        "authMode": settings.auth_mode,
        "signOutUrl": "/cdn-cgi/access/logout" if settings.auth_mode == "cloudflare" else None,
    }


@router.get("/activity", dependencies=[Depends(require_member)])
def activity(
    db: Session = Depends(get_db),
    limit: int = Query(200, ge=1, le=500),
    object_type: str | None = Query(None, alias="objectType"),
    object_id: str | None = Query(None, alias="objectId"),
) -> list[dict[str, Any]]:
    return list_entries(db, limit=limit, object_type=object_type, object_id=object_id)


class NewUser(CamelModel):
    email: str = Field(min_length=3)
    name: str | None = None
    role: str = "editor"


class UserPatch(CamelModel):
    name: str | None = None
    role: str | None = None
    active: bool | None = None


def _check_role(role: str | None) -> None:
    if role is not None and role not in ROLES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=f"A role is one of: {', '.join(ROLES)}.")


@router.get("/users", dependencies=[Depends(require_admin)])
def list_users(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    users = db.scalars(select(User)).all()
    # Waiting for a role first, then by name.
    return [user_to_dict(user) for user in sorted(users, key=lambda item: (item.role is not None, item.name.lower()))]


@router.post("/users")
def add_user(data: NewUser, db: Session = Depends(get_db), admin: CurrentUser = Depends(require_admin)) -> dict[str, Any]:
    """Add someone before they first sign in. They still need to be on the Cloudflare Access allowlist."""
    email = data.email.strip().lower()
    if "@" not in email:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Enter an email address.")
    _check_role(data.role)
    if db.scalar(select(User.id).where(User.email == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"{email} is already a Studio user.")
    user = User(email=email, name=(data.name or "").strip() or default_name(email), role=data.role,
                active=True, added_by=admin.email)
    db.add(user)
    db.commit()
    record(db, "added_user", "user", user.id, user.name, {"email": email, "role": user.role})
    return user_to_dict(user)


@router.patch("/users/{user_id}")
def update_user(
    user_id: uuid.UUID, data: UserPatch, db: Session = Depends(get_db), admin: CurrentUser = Depends(require_admin)
) -> dict[str, Any]:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")
    changes = data.model_dump(exclude_unset=True)
    _check_role(changes.get("role"))
    if "role" in changes and changes["role"] is None:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Choose a role, or switch the user off.")
    losing_admin = user.role == "admin" and user.active and (
        changes.get("role", "admin") != "admin" or changes.get("active", True) is False)
    if losing_admin:
        if user.email in settings.admin_emails:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail=f"{user.email} is always an admin: it is set in STUDIO_ADMIN_EMAILS on the server.")
        admins = db.scalar(select(func.count()).select_from(User).where(User.role == "admin", User.active.is_(True)))
        if admins <= 1:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The Studio needs at least one admin.")
    if changes.get("active") is False and user.email == admin.email:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="You cannot switch yourself off.")
    before = {"name": user.name, "role": user.role, "active": user.active}
    if "name" in changes:
        user.name = (changes["name"] or "").strip() or default_name(user.email)
    if "role" in changes:
        user.role = changes["role"]
    if "active" in changes:
        user.active = bool(changes["active"])
    db.commit()
    after = {"name": user.name, "role": user.role, "active": user.active}
    changed = {key: [before[key], after[key]] for key in after if before[key] != after[key]}
    if changed:
        record(db, "changed_user", "user", user.id, user.name, {"email": user.email, **changed})
    return user_to_dict(user)
