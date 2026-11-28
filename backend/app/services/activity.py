"""The activity log: who did what to which guide, Journey or user, and when.

Each entry names the signed-in user, or "Studio" for work no person started
(startup loading, the content sync worker). Edits arrive with every autosave,
so a run of edits by one person to one item within half an hour is one entry.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import current_user
from app.models.user import ActivityEntry

SYSTEM_EMAIL = "studio"
SYSTEM_NAME = "Studio"
EDIT_WINDOW = timedelta(minutes=30)


def record(
    db: Session,
    action: str,
    object_type: str,
    object_id: uuid.UUID | str | None,
    label: str = "",
    detail: dict[str, Any] | None = None,
    *,
    commit: bool = True,
) -> None:
    """Add one entry. With commit=False it joins the caller's transaction."""
    user = current_user()
    email, name = (user.email, user.name) if user else (SYSTEM_EMAIL, SYSTEM_NAME)
    object_key = str(object_id) if object_id is not None else None
    now = datetime.now(UTC)
    if action == "edited" and object_key is not None:
        last = db.scalar(
            select(ActivityEntry)
            .where(ActivityEntry.object_type == object_type, ActivityEntry.object_id == object_key)
            .order_by(ActivityEntry.at.desc())
            .limit(1)
        )
        if last is not None and last.action == "edited" and last.actor_email == email:
            at = last.at if last.at.tzinfo else last.at.replace(tzinfo=UTC)
            if now - at < EDIT_WINDOW:
                last.at = now
                last.object_label = label or last.object_label
                if commit:
                    db.commit()
                return
    db.add(ActivityEntry(
        at=now, actor_email=email, actor_name=name, action=action, object_type=object_type,
        object_id=object_key, object_label=label, detail_json=detail or {},
    ))
    if commit:
        db.commit()
    else:
        db.flush()


def entry_to_dict(entry: ActivityEntry) -> dict[str, Any]:
    return {
        "id": str(entry.id),
        "at": entry.at.isoformat() if entry.at else None,
        "actorEmail": entry.actor_email,
        "actorName": entry.actor_name,
        "action": entry.action,
        "objectType": entry.object_type,
        "objectId": entry.object_id,
        "objectLabel": entry.object_label,
        "detail": entry.detail_json or {},
    }


def list_entries(
    db: Session, limit: int = 200, object_type: str | None = None, object_id: str | None = None
) -> list[dict[str, Any]]:
    query = select(ActivityEntry).order_by(ActivityEntry.at.desc()).limit(max(1, min(limit, 500)))
    if object_type:
        query = query.where(ActivityEntry.object_type == object_type)
    if object_id:
        query = query.where(ActivityEntry.object_id == object_id)
    return [entry_to_dict(entry) for entry in db.scalars(query)]
