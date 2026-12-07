"""Journey reads, JSON payloads and validation, shared by routes, loader and publish."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import Guide
from app.models.journey import Journey, JourneyPoem
from app.services.json_schema import validate_json_schema

# Same rule as journey.schema.json: a file name beside journey.json, no folders.
COVER_FILE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*\.(png|jpg|jpeg|webp)$")


def get_journey(db: Session, journey_id: uuid.UUID) -> Journey:
    journey = db.scalar(select(Journey).options(selectinload(Journey.poems).selectinload(JourneyPoem.poem))
                        .where(Journey.id == journey_id))
    if journey is None:
        raise HTTPException(status_code=404, detail="Journey not found.")
    return journey


def payload(journey: Journey) -> dict[str, Any]:
    return {"schemaVersion": 1, "journey": {
        "id": journey.external_id, "version": journey.version, "status": journey.status,
        "title": journey.title, "subtitle": journey.subtitle, "curator": journey.curator,
        "introduction": journey.introduction_json,
        **({"closing": journey.closing_json} if journey.closing_json else {}),
        **({"coverImage": journey.cover_image_json} if journey.cover_image_json else {}),
    }, "poems": [{"poemId": item.poem.external_id, "note": item.note_json}
                  for item in sorted(journey.poems, key=lambda item: item.order_index)]}


def published_version(journey: Journey) -> int | None:
    """The version in exports/journeys of this Journey, or None when it is not published."""
    from app.core.config import settings

    if not journey.external_id:
        return None
    try:
        path = settings.published_journeys_dir / journey.external_id / "journey.json"
        version = json.loads(path.read_text(encoding="utf-8"))["journey"]["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return version if isinstance(version, int) else None


def _attribution(journey: Journey) -> dict[str, Any]:
    from sqlalchemy.orm import object_session

    from app.services.serialization import attribution

    return attribution(object_session(journey), journey)


def _version_state(journey: Journey) -> dict[str, Any]:
    """The number the next saved change moves a fixed version to, and whether it is fixed."""
    from sqlalchemy.orm import object_session

    from app.services.journey_versions import is_fixed, next_free_version

    db = object_session(journey)
    if db is None:
        return {"nextFreeVersion": journey.version + 1, "versionFixed": journey.status == "exported"}
    return {"nextFreeVersion": next_free_version(db, journey), "versionFixed": is_fixed(db, journey)}


def matches_published(journey: Journey) -> bool:
    """True when exports/journeys holds exactly this Journey: the same version and the same content."""
    from app.core.config import settings
    from app.services.journey_versions import same_content

    try:
        path = settings.published_journeys_dir / journey.external_id / "journey.json"
        existing = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(existing, dict) or (existing.get("journey") or {}).get("version") != journey.version:
        return False
    return same_content(existing, payload(journey))


def detail(journey: Journey) -> dict[str, Any]:
    data = payload(journey)
    return {"id": str(journey.id), "externalId": journey.external_id,
            **{key: value for key, value in data["journey"].items() if key != "id"},
            "publishedVersion": published_version(journey),
            **_version_state(journey),
            **_attribution(journey),
            "closing": journey.closing_json,
            "coverImage": journey.cover_image_json,
            "poems": [{**item, "title": row.poem.title, "author": row.poem.author}
                      for item, row in zip(data["poems"], sorted(journey.poems, key=lambda item: item.order_index))]}


def _issue(code: str, message: str, target_type: str, target_id: str) -> dict[str, Any]:
    return {"severity": "blocking", "code": code, "message": message,
            "targetType": target_type, "targetId": target_id}


def _reader_text_issues(journey: Journey) -> list[dict[str, Any]]:
    """Journey introductions, notes and closings must not quote a reader-text poem."""
    from app.services.reader_text.bamba_words import scan_journey

    editions: dict[str, str] = {}
    issues: list[dict[str, Any]] = []
    for item in journey.poems:
        poem = item.poem
        if poem.text_source != "reader":
            continue
        if not poem.edition_text:
            issues.append(_issue("journey_edition_missing",
                                 f"{poem.title} needs its edition text in Studio, so this Journey can be checked "
                                 "for quotations.", "poem", poem.external_id))
            continue
        editions[poem.external_id] = poem.edition_text
    if editions:
        for raw in scan_journey(payload(journey), editions):
            issues.append({**_issue(raw["code"], f"{raw['message']} Use your own words.", "journey",
                                    journey.external_id), "field": raw["target"]})
    return issues


def validation(db: Session, journey: Journey) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    if not journey.introduction_json:
        issues.append(_issue("missing_introduction", "Write a Journey Introduction.", "journey", journey.external_id))
    if not journey.poems:
        issues.append(_issue("no_poems", "Add at least one poem.", "journey", journey.external_id))
    cover = journey.cover_image_json
    if not cover or not cover.get("path"):
        issues.append(_issue("missing_cover", "Add a cover image. A Journey cannot be published without one.",
                             "journey", journey.external_id))
    elif not COVER_FILE_NAME.match(cover["path"]):
        issues.append(_issue("cover_image_path", "Give the cover image a file name such as cover.jpg: "
                             "letters, numbers, - or _, ending in .png, .jpg, .jpeg or .webp, with no folders.",
                             "journey", journey.external_id))
    if cover and not cover.get("alt"):
        issues.append(_issue("missing_cover_alt", "Describe the cover image for readers who cannot see it.",
                             "journey", journey.external_id))
    for item in journey.poems:
        if not item.note_json:
            issues.append(_issue("missing_note", f"Write a Journey Note for {item.poem.title}.",
                                 "poem", item.poem.external_id))
    if not issues:
        issues = [_issue("schema", message, "journey", journey.external_id)
                  for message in validate_json_schema(payload(journey), "journey.schema.json")]
    issues.extend(_reader_text_issues(journey))
    # As for guides: an open blocking note stops export and publishing.
    for note in journey.review_comments:
        if note.status == "open" and note.severity == "blocking":
            issues.append({"severity": "blocking", "code": "open_blocking_review_comment", "message": note.comment,
                           "targetType": note.target_type, "targetId": note.target_external_id})
    for item in journey.poems:
        if not db.scalar(select(Guide.id).where(Guide.poem_id == item.poem_id,
                                              Guide.status.in_(["approved", "exported"]))):
            issues.append({"severity": "blocking", "code": "poem_without_approved_guide",
                           "message": f"{item.poem.title} needs an approved or exported guide.",
                           "targetType": "poem", "targetId": item.poem.external_id})
    return {"valid": not issues, "blockingCount": len(issues), "issues": issues}
