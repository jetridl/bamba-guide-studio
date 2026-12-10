from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Guide, GuidePage, GuideSession, Poem, PoemChunk, PoemSection
from app.services.json_schema import guide_schema_name, validate_json_schema
from app.services.page_types import derive_round_type
from app.services.serialization import guide_to_dict


def import_guide(db: Session, payload: dict[str, Any]) -> dict[str, Any]:
    """Import a file into Studio's working copy. It replaces the working copy and sets it to draft."""
    check_guide_schema(payload)
    poem = upsert_poem(db, payload)

    guide_data = payload["guide"]
    guide = db.scalar(
        select(Guide).where(
            Guide.external_id == guide_data["id"],
            Guide.version == 0,
        )
    )
    if guide is None:
        guide = Guide(external_id=guide_data["id"], version=0)
        db.add(guide)
    else:
        for session in list(guide.sessions):
            db.delete(session)
        for review in list(guide.reviews):
            db.delete(review)
        db.flush()
    _fill_guide(db, guide, poem, payload)
    guide.status = "draft"
    # The file's words come from outside the Studio: no Studio user has worked on them yet.
    guide.contributors_json, guide.submitted_by, guide.approved_by = [], None, None
    db.commit()
    db.refresh(guide)
    return guide_to_dict(guide)


def add_saved_version(db: Session, payload: dict[str, Any], poem: Poem) -> Guide:
    """Add a file as a read-only saved version, numbered by its guide.version. Leaves the working copy alone."""
    version = payload["guide"]["version"]
    guide = Guide(external_id=payload["guide"]["id"], version=version)
    db.add(guide)
    _fill_guide(db, guide, poem, payload)
    guide.status = "draft"
    db.flush()
    return guide


def check_guide_schema(payload: dict[str, Any]) -> None:
    schema_errors = validate_json_schema(payload, guide_schema_name(payload))
    if schema_errors:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"message": "Guide JSON does not match schema", "errors": schema_errors},
        )


def upsert_poem(db: Session, payload: dict[str, Any]) -> Poem:
    """Create or update the poem, its sections and its chunks. Chunks are never deleted."""
    structure = None
    poem_data = payload["poem"]
    poem = db.scalar(select(Poem).where(Poem.external_id == poem_data["id"]))
    reader = poem_data.get("textSource") == "reader"
    if payload.get("schemaVersion") in {2, 3}:
        structure = {key: payload[key] for key in ("stanzas", "lines", "chunks")}
        if reader:
            # A reader-text input has no words. Chunk text, for the editor's preview
            # only, comes from the edition Studio holds when it still fits the lines.
            private = _edition_line_texts(poem, payload["lines"])
            payload = {**payload, "lines": [{**line, "text": private.get(line["id"], "")}
                                            for line in payload["lines"]]}
        line_by_id = {line["id"]: line for line in payload["lines"]}
        if len(line_by_id) != len(payload["lines"]):
            raise HTTPException(status_code=422, detail="Line IDs must be unique.")
        stanza_ids = {stanza["id"] for stanza in payload["stanzas"]}
        if any(line["stanzaId"] not in stanza_ids for line in payload["lines"]):
            raise HTTPException(status_code=422, detail="Line references an unknown stanza.")
        converted = []
        for chunk in payload["chunks"]:
            if any(line_id not in line_by_id for line_id in chunk["lineIds"]):
                raise HTTPException(status_code=422, detail="Chunk references an unknown line.")
            lines = [line_by_id[line_id] for line_id in chunk["lineIds"]]
            converted.append({**chunk, "sectionId": lines[0]["stanzaId"],
                              "text": "\n".join(line["text"] for line in lines)})
        payload = {**payload, "chunks": converted}
    if poem is None:
        poem = Poem(external_id=poem_data["id"])
        db.add(poem)
    poem.structure_json = structure
    poem.title = poem_data["title"]
    poem.author = poem_data["author"]
    poem.text = poem_data.get("text") or ""
    poem.text_source = "reader" if reader else "bundled"
    if reader:
        reader_text = poem_data["readerText"]
        poem.reader_text_json = {key: reader_text[key] for key in ("algorithm", "wordCount", "sha256", "hints")}
        poem.edition_name = reader_text.get("edition")
        # A file without a source link keeps the one set in the Studio: input files
        # written outside it often leave the link out, and a re-import must not lose it.
        if "sourceLink" in reader_text:
            poem.source_link_json = reader_text["sourceLink"]
        # The private edition_text stays: validation compares it with the new fingerprint.
    else:
        poem.reader_text_json = None
        poem.edition_name = None
        poem.source_link_json = None
    poem.year = poem_data.get("year")
    poem.metadata_json = poem_data.get("metadata") or {}
    poem.cover_image_json = poem_data.get("coverImage")
    db.flush()

    section_by_external_id = _reconstruct_sections(db, poem, payload["chunks"])
    _upsert_chunks(db, poem, section_by_external_id, payload["chunks"])
    return poem


def _edition_line_texts(poem: Poem | None, lines: list[dict[str, Any]]) -> dict[str, str]:
    """The stored edition's text for each line ID, or nothing when the edition no longer fits."""
    from app.services.reader_text.edition import edition_lines

    if poem is None or not poem.edition_text:
        return {}
    texts = edition_lines(poem.edition_text)
    ordered = sorted(lines, key=lambda line: line["orderIndex"])
    if len(texts) != len(ordered):
        return {}
    return {line["id"]: text for line, text in zip(ordered, texts)}


def _fill_guide(db: Session, guide: Guide, poem: Poem, payload: dict[str, Any]) -> None:
    guide_data = payload["guide"]
    guide.poem = poem
    guide.title = guide_data["title"]
    guide.description = guide_data.get("description")
    guide.content_version = guide_data.get("version") or 1
    guide.metadata_json = guide_data.get("metadata") or {}
    guide.import_snapshot_json = payload
    db.flush()

    for session_data in payload["sessions"]:
        session = GuideSession(
            external_id=session_data["id"],
            guide=guide,
            session_number=session_data["sessionNumber"],
            title=session_data["title"],
            subtitle=session_data.get("subtitle"),
            focus_summary=session_data.get("focusSummary"),
            order_index=session_data["orderIndex"],
            chunk_ids_json=session_data.get("chunkIds") or infer_session_chunk_ids(session_data),
            metadata_json=session_data.get("metadata") or {},
        )
        db.add(session)
        db.flush()
        for page_data in session_data["pages"]:
            db.add(
                GuidePage(
                    external_id=page_data["id"],
                    session=session,
                    page_type=page_data["type"],
                    order_index=page_data["orderIndex"],
                    title=page_data.get("title"),
                    body_markdown=page_data.get("bodyMarkdown"),
                    prompt=page_data.get("prompt"),
                    chunk_ids_json=page_data.get("chunkIds") or [],
                    round_type=derive_round_type(page_data["type"]),
                    estimated_seconds=page_data.get("estimatedSeconds"),
                    metadata_json=page_data.get("metadata") or {},
                )
            )
    db.flush()


def _reconstruct_sections(
    db: Session, poem: Poem, chunks: list[dict[str, Any]]
) -> dict[str, PoemSection]:
    section_ids: list[str] = []
    for chunk in chunks:
        section_id = chunk.get("sectionId")
        if section_id and section_id not in section_ids:
            section_ids.append(section_id)

    existing_sections = {
        section.external_id: section
        for section in db.scalars(select(PoemSection).where(PoemSection.poem_id == poem.id)).all()
    }
    result: dict[str, PoemSection] = {}
    for order_index, external_id in enumerate(section_ids):
        section = existing_sections.get(external_id)
        if section is None:
            section = PoemSection(external_id=external_id, poem=poem)
            db.add(section)
        section.order_index = order_index
        section.title = None
        result[external_id] = section
    db.flush()
    return result


def infer_session_chunk_ids(session_data: dict[str, Any]) -> list[str]:
    chunk_ids: list[str] = []
    for page in session_data.get("pages") or []:
        for chunk_id in page.get("chunkIds") or []:
            if chunk_id not in chunk_ids:
                chunk_ids.append(chunk_id)
    return chunk_ids


def _upsert_chunks(
    db: Session,
    poem: Poem,
    section_by_external_id: dict[str, PoemSection],
    chunks: list[dict[str, Any]],
) -> None:
    existing_chunks = {
        chunk.external_id: chunk
        for chunk in db.scalars(select(PoemChunk).where(PoemChunk.poem_id == poem.id)).all()
    }
    for chunk_data in chunks:
        chunk = existing_chunks.get(chunk_data["id"])
        if chunk is None:
            chunk = PoemChunk(external_id=chunk_data["id"], poem=poem)
            db.add(chunk)
        chunk.order_index = chunk_data["orderIndex"]
        chunk.text = chunk_data["text"]
        chunk.metadata_json = chunk_data.get("metadata") or {}
        section_id = chunk_data.get("sectionId")
        chunk.section = section_by_external_id.get(section_id) if section_id else None
    db.flush()
