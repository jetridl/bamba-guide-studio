# ruff: noqa: F811
"""Structural revisions preserve history without exposing private edition words."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session
from test_published_guide_loader import db, no_live_exports  # noqa: F401
from test_reader_text import EDITION, reader_payload

from app.models import Guide
from app.services.export_service import build_guided_plan
from app.services.published_guides import load_guide_files
from app.services.reader_text.edition import edition_lines
from app.services.reader_text_service import ReaderTextInput, update_reader_text
from app.services.serialization import guide_to_dict
from app.services.validation_service import validate_guide


def original(reader: bool) -> dict:
    data = reader_payload()
    session = data["sessions"][0]
    ids = [chunk["id"] for chunk in data["chunks"]]
    session["chunkIds"] = ids
    session["pages"][3]["chunkIds"] = ids
    if not reader:
        data["schemaVersion"] = 2
        data["poem"].pop("readerText")
        data["poem"].pop("textSource")
        data["poem"]["text"] = EDITION
        for line, text in zip(data["lines"], edition_lines(EDITION)):
            line.pop("wordCount", None)
            line.pop("edgeNumbers", None)
            line["text"] = text
    return data


@pytest.mark.parametrize("reader", [False, True])
@pytest.mark.parametrize("edition_before_revision", [False, True])
def test_refresh_replaces_learning_structure_without_changing_saved_history(
    db: Session, tmp_path: Path, reader: bool, edition_before_revision: bool,
) -> None:
    old = original(reader)
    path = tmp_path / "guided_plan.json"

    def refresh(data: dict) -> None:
        path.write_text(json.dumps(data))
        report = load_guide_files(db, [("synthetic", path)])
        assert report.failed == []

    refresh(old)
    working = db.scalar(select(Guide).where(Guide.version == 0))
    if reader and edition_before_revision:
        update_reader_text(db, working, ReaderTextInput(textSource="reader", editionText=EDITION))
    new = copy.deepcopy(old)
    new["guide"].update(version=4, metadata={"learningChunkPerSession": True})
    new["chunks"] = [{"id": "learning_chunk_1", "orderIndex": 0,
                      "lineIds": [line["id"] for line in new["lines"]]}]
    session = new["sessions"][0]
    session["chunkIds"] = ["learning_chunk_1"]
    for page in session["pages"]:
        if page["chunkIds"]:
            page["chunkIds"] = ["learning_chunk_1"]
    session["pages"].insert(2, {"id": "today", "type": "poem_chunk", "title": "Today’s lines",
        "chunkIds": ["learning_chunk_1"], "metadata": {"scope": "today_chunks"}})
    for i, page in enumerate(session["pages"]):
        page["orderIndex"] = i
    refresh(new)
    db.expire_all()
    working = db.scalar(select(Guide).where(Guide.version == 0))
    saved = db.scalar(select(Guide).where(Guide.version == 1))
    if reader and not edition_before_revision:
        update_reader_text(db, working, ReaderTextInput(textSource="reader", editionText=EDITION))
    assert working.content_version >= 4
    assert [c["id"] for c in build_guided_plan(working)["chunks"]] == ["learning_chunk_1"]
    assert build_guided_plan(saved)["chunks"] == old["chunks"]
    assert [c["externalId"] for c in guide_to_dict(working)["poem"]["chunks"]] == ["learning_chunk_1"]
    old_preview = guide_to_dict(saved)["poem"]["chunks"]
    assert [c["externalId"] for c in old_preview] == [c["id"] for c in old["chunks"]]
    assert [line for chunk in old_preview for line in chunk["text"].splitlines()] == edition_lines(EDITION)
    if reader:
        payload = build_guided_plan(working)
        assert "text" not in payload["poem"]
        assert all("text" not in line for line in payload["lines"])
        assert payload["poem"]["readerText"] == old["poem"]["readerText"]
    refresh(new)
    assert [c["id"] for c in build_guided_plan(saved)["chunks"]] == [c["id"] for c in old["chunks"]]
    # A retired piece must not become an extra new learning chunk in the editor.
    today = next(p for p in working.sessions[0].pages if p.external_id == "today")
    today.chunk_ids_json = ["learning_chunk_1", old["chunks"][0]["id"]]
    codes = {issue["code"] for issue in validate_guide(working)["issues"]}
    assert "learning_chunk_count" in codes
