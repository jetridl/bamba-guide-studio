"""Exercise the real source catalogue through Studio's version and export model."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session
from test_guides import ROOT
from test_published_guide_loader import db  # noqa: F401

from app.models import Guide
from app.models.journey import Journey
from app.services.export_service import build_guided_plan
from app.services.journey_loader import load_journey_folders
from app.services.journey_service import payload as journey_payload
from app.services.json_schema import validate_json_schema
from app.services.published_guides import load_guide_folder, load_published_guides
from app.services.validation_service import validate_guide


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_catalogue_refresh_retains_versions_and_validates_round_trip(db: Session) -> None:  # noqa: F811
    published = ROOT / "exports/curated_poems"
    sources = ROOT / "guides/json"
    assert load_published_guides(db, published).failed == []
    previous = {
        g.external_id: (g.content_version, g.id)
        for g in db.scalars(select(Guide).where(Guide.version == 0))
    }
    report = load_guide_folder(db, sources)
    assert report.failed == [], report.problems
    for path in sorted(sources.glob("*.json")):
        source = read_json(path)
        info = source["guide"]
        guide = db.scalars(select(Guide).where(Guide.external_id == info["id"], Guide.version == 0)).one()
        assert guide.content_version == info["version"]
        validation = validate_guide(guide)
        if source["poem"].get("textSource") == "reader":
            # Without the private edition text Studio can only wait for it.
            blocking = {i["code"] for i in validation["issues"] if i["severity"] == "blocking"}
            assert blocking == {"edition_text_missing"}, (path, validation["issues"])
            continue
        assert validation["blockingCount"] == 0, (path, validation["issues"])
        result = build_guided_plan(guide)
        assert validate_json_schema(result, "guided-plan.schema.json") == []
        # Catch lost line identities, changed wording, or broken practice selections.
        assert result["poem"]["text"] == source["poem"]["text"]
        assert result["poem"].get("coverImage") == source["poem"].get("coverImage")
        assert [(line["id"], line["stanzaId"], line["text"]) for line in result["lines"]] == [
            (line["id"], line["stanzaId"], line["text"]) for line in source["lines"]
        ]
        assert {c["id"]: c["lineIds"] for c in result["chunks"]} == {
            c["id"]: c["lineIds"] for c in source["chunks"]
        }
        assert [s["id"] for s in result["sessions"]] == [s["id"] for s in source["sessions"]]
        expected_pages = {p["id"]: p for s in source["sessions"] for p in s["pages"]}
        actual_pages = {p["id"]: p for s in result["sessions"] for p in s["pages"]}
        assert actual_pages.keys() == expected_pages.keys()
        for page_id, expected in expected_pages.items():
            actual = actual_pages[page_id]
            for field in ("type", "title", "bodyMarkdown", "prompt"):
                assert actual.get(field) == expected.get(field), (path, page_id, field)
            if expected.get("chunkIds"):
                assert actual["chunkIds"] == expected["chunkIds"], (path, page_id)
        if info["id"] in previous:
            number, working_id = previous[info["id"]]
            assert guide.id == working_id
            if info["version"] > number:
                saved = db.scalars(select(Guide).where(Guide.external_id == info["id"], Guide.version == number)).one()
                assert saved.content_version == number
    # The same files must be safe to refresh a second time.
    again = load_guide_folder(db, sources)
    assert again.failed == [], again.problems
    assert again.loaded == []


def test_journey_sources_refresh_after_guides_without_losing_membership(db: Session) -> None:  # noqa: F811
    assert load_published_guides(db, ROOT / "exports/curated_poems").failed == []
    assert load_guide_folder(db, ROOT / "guides/json").failed == []
    report = load_journey_folders(db, [ROOT / "exports/journeys", ROOT / "guides/journeys"])
    assert report.failed == [], report.problems
    for path in sorted((ROOT / "guides/journeys").glob("*/journey.json")):
        source = read_json(path)
        journey = db.scalars(select(Journey).where(Journey.external_id == source["journey"]["id"])).one()
        result = journey_payload(journey)
        assert validate_json_schema(result, "journey.schema.json") == []
        assert result["journey"]["version"] == source["journey"]["version"]
        assert result["journey"]["introduction"] == source["journey"]["introduction"]
        assert result["journey"]["closing"] == source["journey"]["closing"]
        assert result["poems"] == source["poems"]
        cover = source["journey"].get("coverImage")
        if cover:
            assert (path.parent / cover["path"]).is_file()
    again = load_journey_folders(db, [ROOT / "exports/journeys", ROOT / "guides/journeys"])
    assert again.failed == [], again.problems
    assert again.loaded == []
