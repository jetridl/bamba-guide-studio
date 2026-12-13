from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models import Guide, GuidePage, GuideSession, PoemChunk
from app.services.chunk_ordering import chunk_sort_key
from app.services.guide_structure import structure_for_guide
from app.services.json_schema import guide_schema_name, validate_json_schema
from app.services.page_types import CHUNK_SCOPED_PAGE_TYPES, derive_round_type, is_whole_poem_page


def build_guided_plan(guide: Guide) -> dict[str, Any]:
    if guide.poem.text_source == "reader":
        return _reader_text_plan(guide)
    chunks = sorted(guide.poem.chunks, key=chunk_sort_key)
    sessions = sorted(guide.sessions, key=lambda session: session.order_index)
    return {
        "schemaVersion": 2,
        "guide": {
            "id": guide.external_id,
            "poemId": guide.poem.external_id,
            "title": guide.title,
            "version": guide.content_version,
            "status": guide.status,
            **({"description": guide.description} if guide.description is not None else {}),
            "metadata": guide.metadata_json or {},
        },
        "poem": {
            "id": guide.poem.external_id,
            "title": guide.poem.title,
            "author": guide.poem.author,
            "text": guide.poem.text,
            "year": guide.poem.year,
            "metadata": guide.poem.metadata_json or {},
            **({"coverImage": guide.poem.cover_image_json} if guide.poem.cover_image_json else {}),
        },
        **_poem_structure(guide, chunks),
        "sessions": [_session_json(session) for session in sessions],
    }


def export_guide(db: Session, guide: Guide) -> dict[str, Any]:
    payload = prepare_export(guide)
    mark_exported(db, guide)
    return payload


def mark_exported(db: Session, guide: Guide) -> None:
    if guide.status == "approved":
        guide.status = "exported"
        db.commit()


def prepare_export(guide: Guide) -> dict[str, Any]:
    """Check that the guide may be exported and build its JSON. Changes nothing."""
    from app.services.validation_service import validate_guide

    if guide.status not in {"approved", "exported"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Guide must be approved before export.",
        )

    validation = validate_guide(guide)
    blocking = [issue for issue in validation["issues"] if issue["severity"] == "blocking"]
    if blocking:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Guide has blocking validation issues.", "issues": blocking},
        )

    payload = build_guided_plan(guide)
    payload["guide"]["status"] = "exported"
    schema_errors = validate_json_schema(payload, guide_schema_name(payload))
    if schema_errors:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Export JSON does not match schema.", "errors": schema_errors},
        )
    if guide.poem.text_source == "reader":
        _check_reader_text_payload(guide, payload)
    return payload


def _check_reader_text_payload(guide: Guide, payload: dict[str, Any]) -> None:
    """Re-run the copyright checks on the exact payload that will be written.

    A reader-text guide never carries poem words: refuse any key named text
    under poem or lines, whatever validation said before.
    """
    from app.services.reader_text.edition import reader_text_issues

    if "text" in payload.get("poem", {}) or any("text" in line for line in payload.get("lines", [])):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A reader-text guide must not contain the poem's text. Nothing was exported.",
        )
    if not guide.poem.edition_text:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Add the edition text first: Studio checks the guide against it before export.",
        )
    issues = reader_text_issues(payload, guide.poem.edition_text)
    if issues:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={"message": "Guide has blocking reader-text issues.", "issues": issues},
        )


def _reader_text_plan(guide: Guide) -> dict[str, Any]:
    """Schema version 3 with textSource "reader": the poem's shape and fingerprint, never its words.

    The edition text is private and is not read here. Line word counts, edge
    numbers and the fingerprint are stored values; validation checks that they
    equal what the edition produces.
    """
    poem = guide.poem
    structure = _poem_structure(guide, sorted(poem.chunks, key=chunk_sort_key))
    lines = [{key: value for key, value in line.items() if key != "text"} for line in structure.get("lines", [])]
    reader_text: dict[str, Any] = {key: value for key, value in (poem.reader_text_json or {}).items()
                                   if key in {"algorithm", "wordCount", "sha256", "hints"}}
    if poem.edition_name:
        reader_text["edition"] = poem.edition_name
    if poem.source_link_json:
        reader_text["sourceLink"] = dict(poem.source_link_json)
    sessions = sorted(guide.sessions, key=lambda session: session.order_index)
    return {
        "schemaVersion": 3,
        "guide": {
            "id": guide.external_id,
            "poemId": poem.external_id,
            "title": guide.title,
            "version": guide.content_version,
            "status": guide.status,
            **({"description": guide.description} if guide.description is not None else {}),
            "metadata": guide.metadata_json or {},
        },
        "poem": {
            "id": poem.external_id,
            "title": poem.title,
            "author": poem.author,
            "year": poem.year,
            "metadata": poem.metadata_json or {},
            **({"coverImage": poem.cover_image_json} if poem.cover_image_json else {}),
            "textSource": "reader",
            "readerText": reader_text,
        },
        "stanzas": [dict(stanza) for stanza in structure.get("stanzas", [])],
        "lines": lines,
        "chunks": [dict(chunk) for chunk in structure.get("chunks", [])],
        "sessions": [_session_json(session) for session in sessions],
    }


def _poem_structure(guide: Guide, chunks: list[PoemChunk]) -> dict[str, Any]:
    structure = structure_for_guide(guide)
    if structure:
        return structure
    stanzas: list[dict[str, Any]] = []
    lines: list[dict[str, Any]] = []
    exported_chunks: list[dict[str, Any]] = []
    stanza_ids: dict[str, int] = {}
    stanza_line_counts: dict[str, int] = {}
    for chunk in chunks:
        stanza_id = chunk.section.external_id if chunk.section else "stanza_1"
        if stanza_id not in stanza_ids:
            stanza_ids[stanza_id] = len(stanzas)
            stanza_line_counts[stanza_id] = 0
            stanzas.append({"id": stanza_id, "orderIndex": len(stanzas),
                            "title": chunk.section.title if chunk.section else None})
        ids: list[str] = []
        for index, text in enumerate(chunk.text.splitlines()):
            if not text.strip():
                continue
            line_id = f"{chunk.external_id}__line_{index + 1}"
            ids.append(line_id)
            lines.append({"id": line_id, "stanzaId": stanza_id,
                          "orderIndex": len(lines),
                          "stanzaOrderIndex": stanza_line_counts[stanza_id], "text": text})
            stanza_line_counts[stanza_id] += 1
        exported_chunks.append({"id": chunk.external_id, "orderIndex": len(exported_chunks),
                                "lineIds": ids, "metadata": chunk.metadata_json or {}})
    return {"stanzas": stanzas, "lines": lines, "chunks": exported_chunks}


def _session_json(session: GuideSession) -> dict[str, Any]:
    return {
        "id": session.external_id,
        "sessionNumber": session.session_number,
        "title": session.title,
        "subtitle": session.subtitle,
        "focusSummary": session.focus_summary,
        "orderIndex": session.order_index,
        "chunkIds": session.chunk_ids_json or [],
        "metadata": session.metadata_json or {},
        "pages": [_page_json(page) for page in sorted(session.pages, key=lambda item: item.order_index)],
    }


def _page_chunk_ids(page: GuidePage) -> list[str]:
    """Return the chunk IDs the app needs on the page itself.

    In Studio, a game or poem_chunk page with no chunkIds uses its session's chunks.
    The app parser reads only page chunkIds, so the export writes the inherited IDs out.
    A poem_chunk page with metadata scope "whole_poem" is the app's whole-poem reading
    page: it shows bodyMarkdown and must stay without chunks.
    """
    own = list(page.chunk_ids_json or [])
    if own or page.page_type not in CHUNK_SCOPED_PAGE_TYPES:
        return own
    if is_whole_poem_page(page.page_type, page.metadata_json):
        return own
    return list(page.session.chunk_ids_json or [])


def _page_json(page: GuidePage) -> dict[str, Any]:
    return {
        "id": page.external_id,
        "type": page.page_type,
        "orderIndex": page.order_index,
        "title": page.title,
        "bodyMarkdown": page.body_markdown,
        "prompt": page.prompt,
        "chunkIds": _page_chunk_ids(page),
        "roundType": derive_round_type(page.page_type),
        "estimatedSeconds": page.estimated_seconds,
        "metadata": page.metadata_json or {},
    }
