from __future__ import annotations

import json
import uuid
from dataclasses import asdict
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import (
    add_contributor,
    check_second_editor,
    current_email,
    require_publisher,
    start_attribution,
)
from app.core.config import settings
from app.services.activity import record
from app.core.database import get_db
from app.models import Guide, Poem
from app.models.journey import Journey, JourneyPoem
from app.services.journey_loader import load_journey_folders
from app.services.journey_publish_service import publish_journey
from app.services.content_repository import publication_lock, sync_content
from app.services.journey_service import (
    detail,
    get_journey,
    matches_published,
    payload,
    published_version,
    validation,
)
from app.schemas.api import ReviewCommentPatch, ReviewNoteInput
from app.services.journey_review_service import add_note, list_notes, open_notes, set_note_status
from app.services.review_notes import require_notes_closed
from app.services.journey_versions import is_fixed, next_free_version, restore_version, same_content, saved_versions

router = APIRouter()
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Draft = Annotated[str, StringConstraints(strip_whitespace=True)]


class JourneyCoverInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Drafts may save gaps; validation blocks them before approval.
    path: Draft = ""
    alt: Draft = ""


class JourneyPoemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    poemId: Text
    note: list[Text] = Field(default_factory=list)


class JourneyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    externalId: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$")]
    title: Text
    subtitle: Text
    curator: Text
    # Studio sets the number. A client may send the current one back; any other is refused.
    version: int | None = Field(default=None, ge=1)
    introduction: list[Text] = Field(default_factory=list)
    closing: list[Text] = Field(default_factory=list)
    coverImage: JourneyCoverInput | None = None
    poems: list[JourneyPoemInput] = Field(default_factory=list)


VERSION_IS_AUTOMATIC = (
    "Studio sets the Journey version: a saved change to a published version starts the next one. "
    "To bring in a version by hand, put its journey.json in guides/journeys and click Refresh."
)


def save(db: Session, journey: Journey, data: JourneyInput) -> dict[str, Any]:
    """Save the editable copy. A real change to a fixed version moves it to the next number.

    A real change also sends an approved Journey back to in review, the queue of
    work waiting for approval. A draft stays a draft and a Journey in review stays in review.
    """
    if journey.external_id and journey.external_id != data.externalId:
        raise HTTPException(status_code=409, detail="Journey IDs stay unchanged after creation.")
    creating = journey.version is None
    if creating:
        # A new Journey starts above any version of the same ID in exports/.
        journey.external_id = data.externalId
        expected = (published_version(journey) or 0) + 1
    else:
        expected = journey.version
    if data.version is not None and data.version != expected:
        raise HTTPException(status_code=409, detail=VERSION_IS_AUTOMATIC)
    ids = [item.poemId for item in data.poems]
    if len(ids) != len(set(ids)):
        raise HTTPException(status_code=422, detail="A poem may appear only once in a Journey.")
    candidates = {poem.external_id: poem for poem in db.scalars(select(Poem).where(Poem.external_id.in_(ids)))}
    for poem_id in ids:
        poem = candidates.get(poem_id)
        if poem is None or not db.scalar(select(Guide.id).where(Guide.poem_id == poem.id,
                                                             Guide.status.in_(["approved", "exported"]))):
            raise HTTPException(status_code=409, detail=f"{poem_id} needs an approved or exported guide.")
    before = None if creating else payload(journey)
    journey.external_id = data.externalId
    journey.title, journey.subtitle, journey.curator = data.title, data.subtitle, data.curator
    journey.introduction_json, journey.closing_json = data.introduction, data.closing
    cover = data.coverImage
    journey.cover_image_json = {"path": cover.path, "alt": cover.alt} if cover and (cover.path or cover.alt) else None
    old = {item.poem.external_id: item for item in journey.poems}
    keep: list[JourneyPoem] = []
    for index, item in enumerate(data.poems):
        row = old.get(item.poemId) or JourneyPoem(external_id=f"{data.externalId}:{item.poemId}", poem=candidates[item.poemId])
        row.order_index, row.note_json = index, item.note
        keep.append(row)
    journey.poems = keep
    changed = False
    if creating:
        journey.version, journey.status = expected, "draft"
        start_attribution(journey)
    elif not same_content(before, payload(journey)):
        changed = True
        if is_fixed(db, journey):
            journey.version = next_free_version(db, journey)
            # A new version: only the person who started it has worked on it.
            start_attribution(journey)
        else:
            add_contributor(journey)
        # Approval covers the words as they stood.
        if journey.status in {"approved", "exported"}:
            journey.status = "in_review"
            journey.approved_by = None
    db.add(journey)
    db.commit()
    if creating or changed:
        record(db, "created" if creating else "edited", "journey", journey.id, journey.title,
               {"version": journey.version})
    return detail(get_journey(db, journey.id))


@router.get("/journeys")
def list_journeys(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return [detail(journey) for journey in db.scalars(select(Journey).order_by(Journey.title)).all()]


@router.post("/journeys/refresh", dependencies=[Depends(require_publisher)])
def refresh_journeys(db: Session = Depends(get_db)) -> dict[str, list[str]]:
    """Add published Journeys, then drafts, that Studio does not hold yet. Never overwrites Studio edits."""
    report = load_journey_folders(db, [settings.published_journeys_dir, settings.journeys_dir])
    record(db, "refreshed", "journeys", None, "guides/journeys", {"loaded": report.loaded, "failed": report.failed})
    return asdict(report)


@router.get("/journey-poems")
def eligible_poems(db: Session = Depends(get_db)) -> list[dict[str, str]]:
    poems = db.scalars(select(Poem).where(Poem.id.in_(select(Guide.poem_id).where(
        Guide.status.in_(["approved", "exported"]))))).all()
    return [{"poemId": poem.external_id, "title": poem.title, "author": poem.author} for poem in poems]


@router.post("/journeys")
def create(data: JourneyInput, db: Session = Depends(get_db)) -> dict[str, Any]:
    if db.scalar(select(Journey.id).where(Journey.external_id == data.externalId)):
        raise HTTPException(status_code=409, detail="A Journey already has that ID.")
    return save(db, Journey(), data)


@router.get("/journeys/{journey_id}")
def read(journey_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    return detail(get_journey(db, journey_id))


@router.put("/journeys/{journey_id}")
def update(journey_id: uuid.UUID, data: JourneyInput, db: Session = Depends(get_db)) -> dict[str, Any]:
    return save(db, get_journey(db, journey_id), data)


@router.get("/journeys/{journey_id}/validate")
def validate(journey_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    return validation(db, get_journey(db, journey_id))


@router.post("/journeys/{journey_id}/mark-in-review")
def mark_in_review(journey_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    journey = get_journey(db, journey_id)
    if journey.status == "exported":
        raise HTTPException(status_code=409, detail="This version is published and never changes. "
                            "Edit the Journey and save to start the next version, then mark it in review.")
    journey.status = "in_review"
    journey.submitted_by = current_email()
    db.commit()
    record(db, "marked_in_review", "journey", journey.id, journey.title, {"version": journey.version})
    return detail(journey)


@router.post("/journeys/{journey_id}/approve")
def approve(journey_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    journey = get_journey(db, journey_id)
    if journey.status == "exported":
        return detail(journey)
    if journey.status != "in_review":
        # One editor writes and marks the Journey in review; a second editor approves it.
        raise HTTPException(status_code=409, detail="Mark the Journey in review first. "
                            "A second editor approves what the writer hands over.")
    check_second_editor(journey.contributors_json, journey.submitted_by, "Journey")
    require_notes_closed(len(open_notes(journey)))
    result = validation(db, journey)
    if not result["valid"]:
        raise HTTPException(status_code=409, detail=result)
    journey.status = "approved"
    journey.approved_by = current_email()
    if matches_published(journey):
        # Re-approved after a note, with no change: exports/ holds exactly this version.
        journey.status = "exported"
    db.commit()
    record(db, "approved", "journey", journey.id, journey.title, {"version": journey.version})
    return detail(journey)


@router.get("/journeys/{journey_id}/export", dependencies=[Depends(require_publisher)])
def export(journey_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    journey = get_journey(db, journey_id)
    result = validation(db, journey)
    if journey.status not in {"approved", "exported"} or not result["valid"]:
        raise HTTPException(status_code=409, detail={"message": "Approve a valid Journey before export.", **result})
    journey.status = "exported"
    db.commit()
    record(db, "downloaded", "journey", journey.id, journey.title, {"version": journey.version})
    return Response(content=json.dumps(payload(journey), indent=2), media_type="application/json",
                    headers={"Content-Disposition": f'attachment; filename="{journey.external_id}_journey.json"'})


@router.post("/journeys/{journey_id}/publish", dependencies=[Depends(require_publisher)])
def publish(journey_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Write exports/journeys/<journey_id>/ for the Bamba app, with its cover image."""
    with publication_lock:
        journey = get_journey(db, journey_id)
        result = publish_journey(db, journey, settings.published_journeys_dir,
                                 settings.published_guides_dir, settings.journeys_dir)
        journey.published_by = current_email()
        record(db, "published", "journey", journey.id, journey.title,
               {"version": journey.version, "path": result["path"]})
        result["sync"] = sync_content()
        return result


@router.get("/journeys/{journey_id}/versions")
def list_versions(journey_id: uuid.UUID, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    """The saved versions, newest first. Each one is read-only."""
    journey = get_journey(db, journey_id)
    rows = sorted(saved_versions(db, journey).values(), key=lambda row: row.version, reverse=True)
    return [{"version": row.version, "status": row.status, "title": row.payload_json["journey"]["title"],
             "createdAt": row.created_at.isoformat() if row.created_at else None} for row in rows]


@router.get("/journeys/{journey_id}/versions/{version}")
def read_version(journey_id: uuid.UUID, version: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    journey = get_journey(db, journey_id)
    row = saved_versions(db, journey).get(version)
    if row is None:
        raise HTTPException(status_code=404, detail=f"Version {version} is not saved.")
    poems = {poem.external_id: poem for poem in db.scalars(select(Poem).where(
        Poem.external_id.in_([item["poemId"] for item in row.payload_json["poems"]])))}
    info = row.payload_json["journey"]
    return {"version": row.version, "status": row.status,
            "createdAt": row.created_at.isoformat() if row.created_at else None,
            "externalId": info["id"],
            **{key: value for key, value in info.items() if key not in {"id", "version", "status"}},
            "closing": info.get("closing") or [], "coverImage": info.get("coverImage"),
            "poems": [{**item, "title": poems[item["poemId"]].title if item["poemId"] in poems else item["poemId"],
                       "author": poems[item["poemId"]].author if item["poemId"] in poems else ""}
                      for item in row.payload_json["poems"]]}


@router.post("/journeys/{journey_id}/versions/{version}/restore", dependencies=[Depends(require_publisher)])
def use_version(journey_id: uuid.UUID, version: int, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Make a saved version the latest copy. The latest copy is kept as a version first."""
    journey = get_journey(db, journey_id)
    restore_version(db, journey, version)
    record(db, "restored_version", "journey", journey.id, journey.title, {"from": version, "version": journey.version})
    return detail(get_journey(db, journey_id))


@router.get("/journeys/{journey_id}/review-comments")
def list_review_notes(journey_id: uuid.UUID, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return list_notes(get_journey(db, journey_id))


@router.post("/journeys/{journey_id}/review-comments")
def add_review_note(journey_id: uuid.UUID, payload: ReviewNoteInput, db: Session = Depends(get_db)) -> dict[str, Any]:
    return add_note(db, get_journey(db, journey_id), payload)


@router.patch("/journey-review-comments/{note_id}")
def update_review_note(note_id: uuid.UUID, payload: ReviewCommentPatch, db: Session = Depends(get_db)) -> dict[str, Any]:
    return set_note_status(db, note_id, payload.status)
