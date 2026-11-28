from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import Uuid

from app.core.database import Base
from app.models.guide import json_type

# Each role can do everything the one before it can.
ROLES = ("editor", "publisher", "admin")


class User(Base):
    """A Studio user. Cloudflare Access decides who reaches the Studio; the role decides what they may do.

    Someone who passes Access but has no role yet (role None) is waiting for an admin.
    """

    __tablename__ = "users"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Always stored in lower case.
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    role: Mapped[str | None] = mapped_column(String, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    added_by: Mapped[str | None] = mapped_column(String, nullable=True)


class ActivityEntry(Base):
    """One line of the activity log: who did what to which guide, Journey or user, and when."""

    __tablename__ = "activity_log"
    __table_args__ = (
        Index("ix_activity_log_at", "at"),
        Index("ix_activity_log_object", "object_type", "object_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actor_email: Mapped[str] = mapped_column(String, nullable=False)
    actor_name: Mapped[str] = mapped_column(String, nullable=False)
    action: Mapped[str] = mapped_column(String, nullable=False)
    # "guide", "journey" or "user".
    object_type: Mapped[str] = mapped_column(String, nullable=False)
    object_id: Mapped[str | None] = mapped_column(String, nullable=True)
    object_label: Mapped[str] = mapped_column(String, nullable=False, default="")
    detail_json: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False, default=dict)
