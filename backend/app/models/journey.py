from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base
from app.models.guide import Poem, TimestampMixin, json_type


class Journey(Base, TimestampMixin):
    __tablename__ = "journeys"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    external_id: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    subtitle: Mapped[str] = mapped_column(String, nullable=False, default="")
    curator: Mapped[str] = mapped_column(String, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String, nullable=False, default="draft")
    introduction_json: Mapped[list[str]] = mapped_column(json_type, default=list, nullable=False)
    closing_json: Mapped[list[str]] = mapped_column(json_type, default=list, nullable=False)
    # {"path": "<file name beside journey.json>", "alt": "<screen reader text>"}, or None.
    cover_image_json: Mapped[dict[str, str] | None] = mapped_column(json_type, nullable=True)
    # Who worked on the current version, by email (see Guide): for the second-editor rule.
    contributors_json: Mapped[list[str]] = mapped_column(json_type, default=list, nullable=False)
    submitted_by: Mapped[str | None] = mapped_column(String, nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String, nullable=True)
    published_by: Mapped[str | None] = mapped_column(String, nullable=True)
    poems: Mapped[list[JourneyPoem]] = relationship(
        back_populates="journey", cascade="all, delete-orphan", order_by="JourneyPoem.order_index"
    )
    versions: Mapped[list[JourneyVersion]] = relationship(
        back_populates="journey", cascade="all, delete-orphan", order_by="JourneyVersion.version"
    )
    review_comments: Mapped[list[JourneyReviewComment]] = relationship(
        back_populates="journey", cascade="all, delete-orphan", order_by="JourneyReviewComment.created_at"
    )


class JourneyPoem(Base):
    __tablename__ = "journey_poems"
    __table_args__ = (
        UniqueConstraint("journey_id", "poem_id", name="uq_journey_poem"),
        UniqueConstraint("journey_id", "external_id", name="uq_journey_poem_external"),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    external_id: Mapped[str] = mapped_column(String, nullable=False)
    journey_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("journeys.id", ondelete="CASCADE"), nullable=False)
    poem_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("poems.id"), nullable=False)
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    note_json: Mapped[list[str]] = mapped_column(json_type, default=list, nullable=False)
    journey: Mapped[Journey] = relationship(back_populates="poems")
    poem: Mapped[Poem] = relationship()


class JourneyVersion(Base):
    """A read-only copy of one Journey version, as journey.json content. One content per number."""

    __tablename__ = "journey_versions"
    __table_args__ = (UniqueConstraint("journey_id", "version", name="uq_journey_version"),)
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    journey_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("journeys.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False)
    payload_json: Mapped[dict[str, Any]] = mapped_column(json_type, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    journey: Mapped[Journey] = relationship(back_populates="versions")


class JourneyReviewComment(Base, TimestampMixin):
    """A review note on a Journey, the same shape as a guide's review note.

    It is about the whole Journey (target_type "journey") or one of its poems
    (target_type "poem", target_external_id the poem ID).
    """

    __tablename__ = "journey_review_comments"
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    external_id: Mapped[str] = mapped_column(String, nullable=False)
    journey_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("journeys.id", ondelete="CASCADE"), nullable=False)
    reviewer: Mapped[str] = mapped_column(String, nullable=False)
    target_type: Mapped[str] = mapped_column(String, nullable=False)
    target_external_id: Mapped[str | None] = mapped_column(String)
    severity: Mapped[str] = mapped_column(String, nullable=False)
    category: Mapped[str] = mapped_column(String, nullable=False)
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    suggested_revision: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String, nullable=False, default="open")
    journey: Mapped[Journey] = relationship(back_populates="review_comments")
