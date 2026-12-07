"""Edit a poem's text source, edition and source link, and render placeholders for the preview.

The edition text is private. It is stored on the poem, read here to build or
check the fingerprint and to fill the preview, and never written anywhere else:
not to exports, published files, the activity log or application logs.
"""

from __future__ import annotations

import copy
from typing import Any, Literal

from fastapi import HTTPException, status
from pydantic import Field
from sqlalchemy.orm import Session

from app.models import Guide, Poem
from app.schemas.api import CamelModel
from app.services.reader_text.edition import (
    ReaderTextError,
    build_shape,
    edition_lines,
    fingerprint,
    render_texts,
    source_link_problem,
)


class SourceLinkInput(CamelModel):
    url: str
    label: str


class ReaderTextInput(CamelModel):
    text_source: Literal["bundled", "reader"] = Field(alias="textSource")
    edition_name: str | None = Field(default=None, alias="editionName")
    edition_text: str | None = Field(default=None, alias="editionText")
    source_link: SourceLinkInput | None = Field(default=None, alias="sourceLink")
    # The editor changed the edition on purpose: build a new fingerprint from it.
    rebuild_fingerprint: bool = Field(default=False, alias="rebuildFingerprint")


class RenderInput(CamelModel):
    texts: list[str | None]


def _refuse(code: int, issue: str, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail={"message": message, "code": issue})


def _ordered_lines(poem: Poem) -> list[dict[str, Any]]:
    return sorted((poem.structure_json or {}).get("lines", []), key=lambda line: line["orderIndex"])


def update_reader_text(db: Session, guide: Guide, data: ReaderTextInput) -> dict[str, Any]:
    from app.services.activity import record
    from app.services.guide_service import _ensure_editable_guide, guide_label, mark_edited
    from app.services.serialization import guide_to_dict

    _ensure_editable_guide(guide)
    poem = guide.poem
    fields = data.model_dump(exclude_unset=True, by_alias=False)
    edited = False
    fingerprint_rebuilt = False

    if data.text_source == "bundled":
        if poem.text_source == "reader":
            if not poem.text or any(not line.get("text") for line in _ordered_lines(poem)):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This poem has no bundled text. A bundled guide comes in through an input file "
                    "that carries the poem's words.",
                )
            poem.text_source = "bundled"
            edited = True
    else:
        if poem.text_source != "reader":
            if not poem.structure_json:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Reader text needs the poem's stanzas and lines. Import the guide as schema "
                    "version 2 or 3 first.",
                )
            poem.text_source = "reader"
            edited = True
        if "edition_name" in fields:
            name = (data.edition_name or "").strip() or None
            edited = edited or name != poem.edition_name
            poem.edition_name = name
        if "source_link" in fields:
            link = ({"url": data.source_link.url.strip(), "label": data.source_link.label.strip()}
                    if data.source_link and data.source_link.url.strip() else None)
            problem = source_link_problem(link)
            if problem:
                raise _refuse(422, "source_link_host", problem)
            edited = edited or link != poem.source_link_json
            poem.source_link_json = link
        if "edition_text" in fields:
            changed, fingerprint_rebuilt = _store_edition(poem, data.edition_text or "", data.rebuild_fingerprint)
            edited = edited or changed

    if edited:
        mark_edited(guide)
    db.commit()
    # The log names what changed, never the edition's words.
    record(db, "edited_reader_text", "guide", guide.id, guide_label(guide),
           {"textSource": poem.text_source, "fingerprintRebuilt": fingerprint_rebuilt})
    db.refresh(guide)
    return guide_to_dict(guide)


def _store_edition(poem: Poem, text: str, rebuild: bool) -> tuple[bool, bool]:
    """Check the edition against the guide's lines and fingerprint, then keep it.

    Returns (content changed, fingerprint rebuilt). Refuses an edition that
    does not match the fingerprint, unless the editor asks to rebuild it.
    """
    if not text.strip():
        poem.edition_text = None
        return False, False
    lines = _ordered_lines(poem)
    texts = edition_lines(text)
    if len(texts) != len(lines):
        raise _refuse(
            422, "edition_line_count",
            f"The edition has {len(texts)} lines and the guide has {len(lines)}. Put one poem line on each "
            "line, with a blank line between stanzas.",
        )
    try:
        built = build_shape(poem.external_id, [line["id"] for line in lines], text)
    except ReaderTextError as error:
        raise _refuse(422, "edition_unusable", str(error)) from None

    stored_shape = {line["id"]: {"wordCount": line.get("wordCount"), "edgeNumbers": line.get("edgeNumbers")}
                    for line in lines}
    built_shape = {line_id: {"wordCount": meta["wordCount"], "edgeNumbers": meta.get("edgeNumbers")}
                   for line_id, meta in built["lines"].items()}
    matches = (bool(poem.reader_text_json) and fingerprint(poem.reader_text_json) == fingerprint(built["readerText"])
               and stored_shape == built_shape)
    rebuilt = False
    if not matches:
        if poem.reader_text_json and not rebuild:
            raise _refuse(
                status.HTTP_409_CONFLICT, "reader_text_stale",
                "This edition does not match the guide's fingerprint, so it was not saved. Check it word by "
                "word against the edition students hold. If the guide should follow this edition, rebuild "
                "the fingerprint.",
            )
        poem.reader_text_json = fingerprint(built["readerText"])
        structure = copy.deepcopy(poem.structure_json)
        for line in structure["lines"]:
            line.pop("edgeNumbers", None)
            line.update(built["lines"][line["id"]])
        poem.structure_json = structure
        rebuilt = True
    poem.edition_text = text
    _fill_chunk_texts(poem, {line["id"]: line_text for line, line_text in zip(lines, texts)})
    return rebuilt, rebuilt


def _fill_chunk_texts(poem: Poem, texts: dict[str, str]) -> None:
    """Chunk text, private like the edition, so the editor's game and chunk previews read the poem."""
    by_id = {chunk["id"]: chunk for chunk in (poem.structure_json or {}).get("chunks", [])}
    for chunk in poem.chunks:
        data = by_id.get(chunk.external_id)
        if data is not None:
            chunk.text = "\n".join(texts.get(line_id, "") for line_id in data["lineIds"])


def render_preview(guide: Guide, texts: list[str | None]) -> list[str | None]:
    """Fill {{poem}}, {{line:…}}, {{lines:…}} and {{words:…}} the way the app will, for the editor only."""
    poem = guide.poem
    lines = _ordered_lines(poem)
    if poem.text_source == "reader":
        display = edition_lines(poem.edition_text)
    else:
        display = [line.get("text") or "" for line in lines]
    if not lines or len(display) != len(lines):
        return texts
    breaks = {index for index in range(len(lines) - 1) if lines[index]["stanzaId"] != lines[index + 1]["stanzaId"]}
    return render_texts(texts, [line["id"] for line in lines], display, breaks)
