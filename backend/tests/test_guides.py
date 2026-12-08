from __future__ import annotations

import json
import os
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["DATABASE_URL"] = "sqlite+pysqlite:///:memory:"
os.environ["LOAD_PUBLISHED_GUIDES"] = "false"
os.environ["AUTH_MODE"] = "dev"
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.json_schema import validate_json_schema  # noqa: E402


WRITER = {"X-Studio-Dev-User": "writer@test"}
APPROVER = {"X-Studio-Dev-User": "approver@test"}


def approve(client: TestClient, url: str):
    """Approve the way the team does: the writer marks the guide in review, then a second editor approves."""
    client.post(url.removesuffix("/approve") + "/mark-in-review", headers=WRITER)
    return client.post(url, headers=APPROVER)


@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=engine)

    def override_get_db() -> Generator[Session, None, None]:
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def load_example() -> dict:
    return json.loads((ROOT / "example-guided-plan.json").read_text())


def test_import_guide_reconstructs_sections_and_returns_detail(client: TestClient) -> None:
    response = client.post("/api/import/guide", json=load_example())

    assert response.status_code == 200
    data = response.json()
    assert data["externalId"] == "the_tyger_guide_v1"
    assert data["version"] == 0
    assert data["versionLabel"] == "latest"
    assert data["status"] == "draft"
    assert data["poem"]["chunks"][0]["sectionId"] == "stanza_1"


def test_duplicate_import_overwrites_latest_without_new_list_entry(client: TestClient) -> None:
    payload = load_example()

    first = client.post("/api/import/guide", json=payload).json()
    second = client.post("/api/import/guide", json=payload).json()
    guides = client.get("/api/guides").json()

    assert first["id"] == second["id"]
    assert second["version"] == 0
    assert len(guides) == 1
    assert guides[0]["versionLabel"] == "latest"


def test_save_version_snapshots_latest_and_keeps_grouped_list(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()

    save_response = client.post(f"/api/guides/{imported['id']}/save-version")
    guides = client.get("/api/guides").json()

    assert save_response.status_code == 200
    assert save_response.json()["versionLabel"] == "latest"
    assert len(guides) == 1
    assert guides[0]["savedVersions"] == [1]
    assert guides[0]["savedVersionCount"] == 1


def test_versions_endpoint_lists_latest_and_saved_versions_with_timestamps(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()
    client.post(f"/api/guides/{imported['id']}/save-version")

    versions = client.get(f"/api/guides/{imported['id']}/versions").json()

    assert [version["versionLabel"] for version in versions] == ["latest", "v1"]
    assert versions[0]["isLatest"] is True
    assert versions[1]["isLatest"] is False
    assert versions[1]["timestamp"]


def test_saved_version_is_read_only_and_can_restore_latest(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()
    client.post(f"/api/guides/{imported['id']}/save-version")
    versions = client.get(f"/api/guides/{imported['id']}/versions").json()
    saved = next(version for version in versions if version["version"] == 1)
    saved_detail = client.get(f"/api/guides/{saved['id']}").json()
    saved_page = saved_detail["sessions"][0]["pages"][0]

    patch_response = client.patch(f"/api/pages/{saved_page['id']}", json={"title": "Changed"})
    restore_response = client.post(f"/api/guides/{saved['id']}/restore-latest")

    assert patch_response.status_code == 409
    assert restore_response.status_code == 200
    assert restore_response.json()["versionLabel"] == "latest"


def test_import_rejects_invalid_schema(client: TestClient) -> None:
    response = client.post("/api/import/guide", json={"schemaVersion": 1})

    assert response.status_code == 422
    assert "Guide JSON does not match schema" in response.text


@pytest.mark.parametrize(
    ("page_type", "round_type"),
    [
        ("first_letter_game", "firstLetter"),
        ("last_word_game", "lastWord"),
        ("first_last_word_game", "firstAndLast"),
        ("hidden_word_game", "hiddenWord"),
    ],
)
def test_game_round_type_is_derived_from_page_type(
    client: TestClient, page_type: str, round_type: str
) -> None:
    payload = load_example()
    payload["sessions"][0]["pages"][0]["type"] = page_type
    payload["sessions"][0]["pages"][0]["roundType"] = "readThrough"
    payload["sessions"][0]["pages"][0]["chunkIds"] = ["stanza_1_line_1"]

    response = client.post("/api/import/guide", json=payload)
    assert response.status_code == 200
    assert response.json()["sessions"][0]["pages"][0]["roundType"] == round_type
    validation = client.get(f"/api/guides/{response.json()['id']}/validate")
    approved = approve(client, f"/api/guides/{response.json()['id']}/approve")
    exported = client.get(f"/api/guides/{response.json()['id']}/export").json()

    assert validation.status_code == 200
    assert approved.status_code == 200
    exported_page = exported["sessions"][0]["pages"][0]
    assert exported_page["type"] == page_type
    assert exported_page["roundType"] == round_type
    assert exported_page["id"] == payload["sessions"][0]["pages"][0]["id"]
    assert exported_page["chunkIds"] == ["stanza_1_line_1"]
    assert not [
        issue
        for issue in validation.json()["issues"]
        if issue["severity"] == "blocking" and issue["code"] in {"schema", "unknown_page_type"}
    ]


@pytest.mark.parametrize("page_type", ["poem_chunk", "hidden_word_game"])
def test_chunk_scoped_page_exports_inherited_session_chunks(client: TestClient, page_type: str) -> None:
    # The app parser reads only page chunkIds, so inherited session chunks must be written out.
    payload = load_example()
    payload["sessions"][0]["chunkIds"] = ["stanza_1_line_1", "stanza_1_line_2"]
    payload["sessions"][0]["pages"][0]["type"] = page_type
    payload["sessions"][0]["pages"][0]["chunkIds"] = []

    imported = client.post("/api/import/guide", json=payload).json()
    validation = client.get(f"/api/guides/{imported['id']}/validate").json()
    approved = approve(client, f"/api/guides/{imported['id']}/approve")
    exported = client.get(f"/api/guides/{imported['id']}/export").json()

    assert approved.status_code == 200
    assert imported["sessions"][0]["pages"][0]["chunkIds"] == []
    assert exported["sessions"][0]["chunkIds"] == ["stanza_1_line_1", "stanza_1_line_2"]
    assert exported["sessions"][0]["pages"][0]["chunkIds"] == ["stanza_1_line_1", "stanza_1_line_2"]
    assert not [issue for issue in validation["issues"] if issue["severity"] == "blocking"]


def test_poem_cover_survives_import_and_export(client: TestClient) -> None:
    source = json.loads((ROOT / "exports/curated_poems/alfred-lord-tennyson--the-eagle/guided_plan.json").read_text())
    cover = {"path": "cover.png", "alt": "An eagle perched above a grey sea."}
    source["poem"]["coverImage"] = cover
    source["guide"]["version"] = 2

    imported = client.post("/api/import/guide", json=source)

    assert imported.status_code == 200, imported.text
    guide_id = imported.json()["id"]
    assert imported.json()["poem"]["coverImage"] == cover
    assert client.get(f"/api/guides/{guide_id}").json()["poem"]["coverImage"] == cover
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 200
    exported = client.get(f"/api/guides/{guide_id}/export").json()
    assert exported["poem"]["coverImage"] == cover
    assert exported["guide"]["version"] == 2
    assert exported["poem"]["metadata"] == source["poem"]["metadata"]
    for key in ("stanzas", "lines", "chunks"):
        assert exported[key] == source[key]


@pytest.mark.parametrize("path", ["../cover.png", "images/cover.png", "https://example.com/cover.png", "cover.svg"])
def test_poem_cover_requires_an_adjacent_image_filename(client: TestClient, path: str) -> None:
    source = json.loads((ROOT / "exports/curated_poems/alfred-lord-tennyson--the-eagle/guided_plan.json").read_text())
    source["poem"]["coverImage"] = {"path": path, "alt": "An eagle above the sea."}

    assert client.post("/api/import/guide", json=source).status_code == 422


def test_whole_poem_reading_page_keeps_empty_chunk_ids(client: TestClient) -> None:
    payload = load_example()
    payload["sessions"][0]["chunkIds"] = ["stanza_1_line_1"]
    page = payload["sessions"][0]["pages"][0]
    page["type"] = "poem_chunk"
    page["chunkIds"] = []
    page["bodyMarkdown"] = payload["poem"]["text"]
    exported_v1 = client.post("/api/import/guide", json=payload).json()
    assert approve(client, f"/api/guides/{exported_v1['id']}/approve").status_code == 200
    v2 = client.get(f"/api/guides/{exported_v1['id']}/export").json()
    v2["sessions"][0]["pages"][0]["metadata"] = {"scope": "whole_poem"}
    v2["sessions"][0]["pages"][0]["chunkIds"] = []

    imported = client.post("/api/import/guide", json=v2).json()
    assert approve(client, f"/api/guides/{imported['id']}/approve").status_code == 200
    exported = client.get(f"/api/guides/{imported['id']}/export").json()

    assert exported["sessions"][0]["pages"][0]["chunkIds"] == []


def _session_of(types: list[str], *, minutes: int | None = 7) -> dict:
    """The example guide with one session built from these page types, in order."""
    payload = load_example()
    session = payload["sessions"][0]
    session["metadata"] = {"estimatedMinutes": minutes} if minutes is not None else {}
    session["pages"] = [
        {"id": f"page_{index:02d}", "type": page_type, "orderIndex": index,
         "title": f"Step {index}", "bodyMarkdown": "A line of prose for this step.", "chunkIds": []}
        for index, page_type in enumerate(types)
    ]
    return payload


def _codes(client: TestClient, payload: dict, code: str) -> list[dict]:
    imported = client.post("/api/import/guide", json=payload)
    assert imported.status_code == 200, imported.text
    validation = client.get(f"/api/guides/{imported.json()['id']}/validate").json()
    return [issue for issue in validation["issues"] if issue["code"] == code]


def test_two_neighbouring_games_are_two_games_not_six_pages(client: TestClient) -> None:
    """A game is authored one page per chunk, so its pages must count once."""
    payload = _session_of(["first_letter_game"] * 3 + ["hidden_word_game"] * 3)

    assert _codes(client, payload, "too_many_games_in_row") == []


def test_four_games_in_a_row_still_warn(client: TestClient) -> None:
    payload = _session_of(["first_letter_game", "hidden_word_game", "last_word_game", "first_last_word_game"])

    warnings = _codes(client, payload, "too_many_games_in_row")

    assert len(warnings) == 1 and warnings[0]["targetId"] == "page_03"


def test_a_long_session_warns_however_little_time_it_claims(client: TestClient) -> None:
    """Eighteen steps is twelve minutes at the library's pace, so the claim cannot excuse it."""
    nineteen = ["commentary"] * 19

    assert len(_codes(client, _session_of(nineteen, minutes=10), "too_many_pages")) == 1
    assert len(_codes(client, _session_of(nineteen, minutes=None), "too_many_pages")) == 1


def test_a_session_within_the_step_limit_is_left_alone(client: TestClient) -> None:
    """Eighteen steps pass, and a game's pages do not count against them."""
    assert _codes(client, _session_of(["commentary"] * 18), "too_many_pages") == []
    # Six pages of games, two steps, well under the limit.
    games = ["first_letter_game"] * 3 + ["hidden_word_game"] * 3
    assert _codes(client, _session_of(games + ["commentary"] * 16), "too_many_pages") == []


def test_two_games_of_one_type_back_to_back_read_as_two(client: TestClient) -> None:
    """Parts number from 1, so a repeated type does not merge into one game."""
    payload = _session_of(["last_word_game"] * 8)
    first = client.post("/api/import/guide", json=payload).json()
    # Without the part numbers, eight pages of one type are one game.
    assert [issue for issue in client.get(f"/api/guides/{first['id']}/validate").json()["issues"]
            if issue["code"] == "too_many_games_in_row"] == []
    assert approve(client, f"/api/guides/{first['id']}/approve").status_code == 200
    v2 = client.get(f"/api/guides/{first['id']}/export").json()
    for index, page in enumerate(v2["sessions"][0]["pages"]):
        page["metadata"] = {"splitGamePart": index % 2 + 1, "splitGameCount": 2}

    warnings = _codes(client, v2, "too_many_games_in_row")

    assert len(warnings) == 1 and warnings[0]["targetId"] == "page_06"


def _five_chunk_example() -> dict:
    """The example guide, stretched to five chunks, so the chunk suggestion can fire."""
    payload = load_example()
    payload["poem"]["text"] += "\nAnd what shoulder, and what art,"
    payload["chunks"].append(
        {"id": "stanza_1_line_5", "sectionId": "stanza_1", "orderIndex": 4,
         "text": "And what shoulder, and what art,"}
    )
    payload["sessions"][0]["chunkIds"] = [chunk["id"] for chunk in payload["chunks"]]
    return payload


def test_the_whole_poem_page_is_never_said_to_link_many_chunks(client: TestClient) -> None:
    """It links none: the count would be the session's list, which export never writes."""
    payload = _five_chunk_example()
    page = payload["sessions"][0]["pages"][0]
    page["type"] = "poem_chunk"
    page["chunkIds"] = []
    page["bodyMarkdown"] = payload["poem"]["text"]
    # Page metadata exists only in the exported schema, so go round once.
    first = client.post("/api/import/guide", json=payload).json()
    assert approve(client, f"/api/guides/{first['id']}/approve").status_code == 200
    v2 = client.get(f"/api/guides/{first['id']}/export").json()
    v2["sessions"][0]["pages"][0]["metadata"] = {"scope": "whole_poem"}
    v2["sessions"][0]["pages"][0]["chunkIds"] = []

    imported = client.post("/api/import/guide", json=v2)
    assert imported.status_code == 200, imported.text
    validation = client.get(f"/api/guides/{imported.json()['id']}/validate").json()

    assert [issue for issue in validation["issues"] if issue["code"] == "too_many_chunks"] == []
    # It still inherits for the blocking checks, which the app's parser needs.
    assert [issue for issue in validation["issues"] if issue["code"] == "poem_chunk_without_chunks"] == []
    # ...and the export writes no chunks on it.
    assert approve(client, f"/api/guides/{imported.json()['id']}/approve").status_code == 200
    exported = client.get(f"/api/guides/{imported.json()['id']}/export").json()
    assert exported["sessions"][0]["pages"][0]["chunkIds"] == []


def test_an_ordinary_poem_chunk_page_is_still_told_it_links_many(client: TestClient) -> None:
    payload = _five_chunk_example()
    page = payload["sessions"][0]["pages"][0]
    page["type"] = "poem_chunk"
    page["chunkIds"] = [chunk["id"] for chunk in payload["chunks"]]
    page["bodyMarkdown"] = payload["poem"]["text"]

    imported = client.post("/api/import/guide", json=payload)
    assert imported.status_code == 200, imported.text
    validation = client.get(f"/api/guides/{imported.json()['id']}/validate").json()

    suggestions = [issue for issue in validation["issues"] if issue["code"] == "too_many_chunks"]
    assert len(suggestions) == 1 and suggestions[0]["severity"] == "suggestion"


@pytest.mark.parametrize("page_type", ["full_chunk_typing_game", "whole_poem", "recap_previous"])
def test_page_types_the_app_cannot_render_block_export(client: TestClient, page_type: str) -> None:
    payload = load_example()
    page = payload["sessions"][0]["pages"][0]
    page["type"] = page_type
    page["chunkIds"] = ["stanza_1_line_1"]

    imported = client.post("/api/import/guide", json=payload)
    assert imported.status_code == 200
    guide_id = imported.json()["id"]
    validation = client.get(f"/api/guides/{guide_id}/validate").json()

    assert any(
        issue["code"] == "page_type_not_supported_by_app" and issue["severity"] == "blocking"
        for issue in validation["issues"]
    )
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 409
    assert client.get(f"/api/guides/{guide_id}/export").status_code == 409


def test_first_word_game_exports_with_first_word_round(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()
    page = imported["sessions"][0]["pages"][0]
    session = imported["sessions"][0]
    client.patch(f"/api/sessions/{session['id']}", json={"chunkIds": ["stanza_1_line_1"]})
    client.patch(f"/api/pages/{page['id']}", json={"type": "first_word_game", "bodyMarkdown": None})

    assert approve(client, f"/api/guides/{imported['id']}/approve").status_code == 200
    exported_page = client.get(f"/api/guides/{imported['id']}/export").json()["sessions"][0]["pages"][0]

    assert exported_page["type"] == "first_word_game"
    assert exported_page["roundType"] == "firstWord"
    assert exported_page["chunkIds"] == ["stanza_1_line_1"]


def test_full_chunk_typing_round_type_is_still_derived(client: TestClient) -> None:
    payload = load_example()
    page = payload["sessions"][0]["pages"][0]
    page["type"] = "full_chunk_typing_game"
    page["roundType"] = "readThrough"
    page["chunkIds"] = ["stanza_1_line_1"]

    response = client.post("/api/import/guide", json=payload)

    assert response.status_code == 200
    assert response.json()["sessions"][0]["pages"][0]["roundType"] == "fullChunkTyping"


def test_app_format_v2_guide_round_trips_structure(client: TestClient) -> None:
    source = json.loads((ROOT / "guides/json/william-ernest-henley--invictus.json").read_text())

    imported = client.post("/api/import/guide", json=source)
    assert imported.status_code == 200, imported.text
    assert approve(client, f"/api/guides/{imported.json()['id']}/approve").status_code == 200
    exported = client.get(f"/api/guides/{imported.json()['id']}/export").json()

    assert validate_json_schema(exported, "guided-plan.schema.json") == []
    assert exported["stanzas"] == source["stanzas"]
    assert exported["lines"] == source["lines"]
    assert exported["chunks"] == source["chunks"]
    source_pages = [page["id"] for session in source["sessions"] for page in session["pages"]]
    exported_pages = [page["id"] for session in exported["sessions"] for page in session["pages"]]
    assert exported_pages == source_pages


@pytest.mark.parametrize(
    ("session_chunks", "page_chunks", "expected_code"),
    [
        ([], [], "game_without_chunks"),
        (["stanza_1_line_1"], ["stanza_1_line_2"], "page_chunk_outside_session"),
        (["stanza_1_line_1"], ["missing_chunk"], "missing_chunk_reference"),
    ],
)
def test_full_chunk_typing_invalid_chunks_block_export(
    client: TestClient, session_chunks: list[str], page_chunks: list[str], expected_code: str
) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()
    session = imported["sessions"][0]
    page = session["pages"][0]
    assert client.patch(
        f"/api/sessions/{session['id']}", json={"chunkIds": session_chunks}
    ).status_code == 200
    patched = client.patch(
        f"/api/pages/{page['id']}",
        json={"type": "full_chunk_typing_game", "chunkIds": page_chunks},
    )
    assert patched.status_code == 200
    detail = client.get(f"/api/guides/{imported['id']}").json()
    assert detail["sessions"][0]["pages"][0]["roundType"] == "fullChunkTyping"

    validation = client.get(f"/api/guides/{imported['id']}/validate").json()
    assert any(
        issue["code"] == expected_code and issue["severity"] == "blocking"
        for issue in validation["issues"]
    )
    assert approve(client, f"/api/guides/{imported['id']}/approve").status_code == 409
    assert client.get(f"/api/guides/{imported['id']}/export").status_code == 409


def test_page_chunk_selection_must_stay_inside_session_chunks(client: TestClient) -> None:
    payload = load_example()
    payload["sessions"][0]["chunkIds"] = ["stanza_1_line_1"]
    payload["sessions"][0]["pages"][0]["type"] = "hidden_word_game"
    payload["sessions"][0]["pages"][0]["chunkIds"] = ["stanza_1_line_2"]

    imported = client.post("/api/import/guide", json=payload).json()
    validation = client.get(f"/api/guides/{imported['id']}/validate").json()

    assert any(issue["code"] == "page_chunk_outside_session" for issue in validation["issues"])


def test_whole_poem_and_previous_recap_page_types_are_valid(client: TestClient) -> None:
    payload = load_example()
    payload["sessions"][0]["pages"] = [
        {
            "id": "day1_full_poem",
            "type": "whole_poem",
            "orderIndex": 0,
            "title": "The whole poem",
            "bodyMarkdown": None,
            "prompt": None,
            "chunkIds": [],
            "roundType": None,
        },
        {
            "id": "day1_recap_previous",
            "type": "recap_previous",
            "orderIndex": 1,
            "title": "Yesterday's lines",
            "bodyMarkdown": "Return to the sound before moving on.",
            "prompt": None,
            "chunkIds": ["stanza_1_line_1"],
            "roundType": None,
        },
    ]

    response = client.post("/api/import/guide", json=payload)
    validation = client.get(f"/api/guides/{response.json()['id']}/validate").json()

    assert response.status_code == 200
    assert not [
        issue
        for issue in validation["issues"]
        if issue["severity"] == "blocking" and issue["code"] in {"schema", "unknown_page_type", "missing_body"}
    ]


def test_reflection_pages_use_prompt_not_body_markdown(client: TestClient) -> None:
    payload = load_example()
    payload["sessions"][0]["pages"][0]["type"] = "reflection"
    payload["sessions"][0]["pages"][0]["bodyMarkdown"] = None
    payload["sessions"][0]["pages"][0]["prompt"] = "What image from these lines stayed with you?"

    response = client.post("/api/import/guide", json=payload)
    validation = client.get(f"/api/guides/{response.json()['id']}/validate").json()
    approved = approve(client, f"/api/guides/{response.json()['id']}/approve")
    exported = client.get(f"/api/guides/{response.json()['id']}/export").json()

    assert response.status_code == 200
    assert approved.status_code == 200
    assert exported["sessions"][0]["pages"][0]["prompt"] == "What image from these lines stayed with you?"
    assert exported["sessions"][0]["pages"][0]["bodyMarkdown"] is None
    assert not [
        issue
        for issue in validation["issues"]
        if issue["severity"] == "blocking" and issue["code"] in {"missing_prompt", "reflection_body_not_allowed", "schema"}
    ]


def test_reflection_body_markdown_is_rejected_by_schema(client: TestClient) -> None:
    payload = load_example()
    payload["sessions"][0]["pages"][0]["type"] = "reflection"
    payload["sessions"][0]["pages"][0]["bodyMarkdown"] = "This should be a prompt."
    payload["sessions"][0]["pages"][0]["prompt"] = "What image stayed with you?"

    response = client.post("/api/import/guide", json=payload)

    assert response.status_code == 422


def test_chunks_are_ordered_by_section_then_chunk_order(client: TestClient) -> None:
    payload = load_example()
    payload["chunks"] = [
        {
            "id": "s1_l1",
            "sectionId": "section_1",
            "orderIndex": 0,
            "text": "Section one line one",
        },
        {
            "id": "s1_l2",
            "sectionId": "section_1",
            "orderIndex": 1,
            "text": "Section one line two",
        },
        {
            "id": "s2_l1",
            "sectionId": "section_2",
            "orderIndex": 0,
            "text": "Section two line one",
        },
        {
            "id": "s2_l2",
            "sectionId": "section_2",
            "orderIndex": 1,
            "text": "Section two line two",
        },
    ]
    payload["sessions"][0]["chunkIds"] = ["s1_l1", "s1_l2", "s2_l1", "s2_l2"]
    payload["sessions"][0]["pages"][0]["type"] = "poem_chunk"
    payload["sessions"][0]["pages"][0]["chunkIds"] = ["s1_l1", "s1_l2", "s2_l1", "s2_l2"]

    imported = client.post("/api/import/guide", json=payload).json()
    detail = client.get(f"/api/guides/{imported['id']}").json()

    assert [chunk["externalId"] for chunk in detail["poem"]["chunks"]] == ["s1_l1", "s1_l2", "s2_l1", "s2_l2"]


def test_approve_and_export_round_trip_marks_exported(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()

    approve_response = approve(client, f"/api/guides/{imported['id']}/approve")
    assert approve_response.status_code == 200

    export_response = client.get(f"/api/guides/{imported['id']}/export")

    assert export_response.status_code == 200
    exported = export_response.json()
    assert exported["guide"]["id"] == "the_tyger_guide_v1"
    assert exported["guide"]["version"] == 1
    assert exported["guide"]["status"] == "exported"
    assert exported["chunks"][0]["id"] == "stanza_1_line_1"
    assert exported["sessions"][0]["pages"][0]["id"] == "day1_page1"


def test_open_blocking_review_comment_blocks_approval(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()
    review = {
        "schemaVersion": 1,
        "guideId": "the_tyger_guide_v1",
        "reviewer": "editor",
        "summary": "Needs a fix.",
        "comments": [
            {
                "id": "blocking_1",
                "targetType": "page",
                "targetId": "day1_page1",
                "severity": "blocking",
                "category": "clarity",
                "comment": "This page needs revision before export.",
                "suggestedRevision": "Revised copy.",
            }
        ],
    }

    review_response = client.post("/api/import/review", json=review)
    approve_response = approve(client, f"/api/guides/{imported['id']}/approve")

    assert review_response.status_code == 200
    assert approve_response.status_code == 409


def _approved_guide(client: TestClient) -> dict:
    """An imported guide, approved, with its first session and page."""
    imported = client.post("/api/import/guide", json=load_example()).json()
    assert approve(client, f"/api/guides/{imported['id']}/approve").status_code == 200
    return imported


def _status(client: TestClient, guide_id: str) -> str:
    return client.get(f"/api/guides/{guide_id}").json()["status"]


def test_editing_a_page_drops_the_approval(client: TestClient) -> None:
    imported = _approved_guide(client)
    page = imported["sessions"][0]["pages"][0]

    assert client.patch(f"/api/pages/{page['id']}", json={"title": "A new title"}).status_code == 200

    assert _status(client, imported["id"]) == "in_review"
    assert client.get(f"/api/guides/{imported['id']}/export").status_code == 409


def test_an_edited_guide_exports_again_after_a_second_approval(client: TestClient) -> None:
    imported = _approved_guide(client)
    page = imported["sessions"][0]["pages"][0]
    client.patch(f"/api/pages/{page['id']}", json={"title": "A new title"})

    assert approve(client, f"/api/guides/{imported['id']}/approve").status_code == 200
    assert client.get(f"/api/guides/{imported['id']}/export").status_code == 200


def test_editing_an_exported_guide_drops_the_approval(client: TestClient) -> None:
    imported = _approved_guide(client)
    assert client.get(f"/api/guides/{imported['id']}/export").status_code == 200
    assert _status(client, imported["id"]) == "exported"

    client.patch(f"/api/guides/{imported['id']}", json={"title": "The Tyger, revised"})

    assert _status(client, imported["id"]) == "in_review"


EDITS = {
    "guide": lambda client, guide: client.patch(f"/api/guides/{guide['id']}", json={"description": "Fresh words."}),
    "session": lambda client, guide: client.patch(
        f"/api/sessions/{guide['sessions'][0]['id']}", json={"subtitle": "A new subtitle"}
    ),
    "page": lambda client, guide: client.patch(
        f"/api/pages/{guide['sessions'][0]['pages'][0]['id']}", json={"bodyMarkdown": "Fresh words."}
    ),
    "new session": lambda client, guide: client.post(f"/api/guides/{guide['id']}/sessions"),
    "new page": lambda client, guide: client.post(f"/api/sessions/{guide['sessions'][0]['id']}/pages"),
    "duplicated page": lambda client, guide: client.post(
        f"/api/pages/{guide['sessions'][0]['pages'][0]['id']}/duplicate"
    ),
    "deleted page": lambda client, guide: client.delete(f"/api/pages/{guide['sessions'][0]['pages'][0]['id']}"),
    "deleted session": lambda client, guide: client.delete(f"/api/sessions/{guide['sessions'][0]['id']}"),
}


@pytest.mark.parametrize("edit", list(EDITS), ids=list(EDITS))
def test_every_edit_drops_the_approval(client: TestClient, edit: str) -> None:
    imported = _approved_guide(client)

    response = EDITS[edit](client, imported)

    assert response.status_code in {200, 204}, response.text
    assert _status(client, imported["id"]) == "in_review"


def test_reordering_pages_drops_the_approval(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()
    session_id = imported["sessions"][0]["id"]
    assert client.post(f"/api/pages/{imported['sessions'][0]['pages'][0]['id']}/duplicate").status_code == 200
    assert approve(client, f"/api/guides/{imported['id']}/approve").status_code == 200
    pages = client.get(f"/api/guides/{imported['id']}").json()["sessions"][0]["pages"]

    response = client.post(
        f"/api/sessions/{session_id}/pages/reorder",
        json={"items": [{"id": page["id"], "orderIndex": index} for index, page in enumerate(reversed(pages))]},
    )

    assert response.status_code == 200
    assert _status(client, imported["id"]) == "in_review"


def test_an_edit_that_changes_nothing_keeps_the_approval(client: TestClient) -> None:
    imported = _approved_guide(client)
    page = imported["sessions"][0]["pages"][0]
    session = imported["sessions"][0]

    assert client.patch(f"/api/pages/{page['id']}", json={"title": page["title"]}).status_code == 200
    assert client.patch(f"/api/sessions/{session['id']}", json={"title": session["title"]}).status_code == 200
    assert client.post(
        f"/api/sessions/{session['id']}/pages/reorder",
        json={"items": [{"id": item["id"], "orderIndex": index} for index, item in enumerate(session["pages"])]},
    ).status_code == 200

    assert _status(client, imported["id"]) == "approved"


def test_the_version_cannot_be_raised_by_hand(client: TestClient) -> None:
    imported = _approved_guide(client)

    response = client.patch(f"/api/guides/{imported['id']}", json={"contentVersion": 2})

    assert response.status_code == 409
    guide = client.get(f"/api/guides/{imported['id']}").json()
    assert (guide["contentVersion"], guide["status"]) == (imported["contentVersion"], "approved")


def test_a_patch_cannot_approve_a_guide(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()

    response = client.patch(f"/api/guides/{imported['id']}", json={"status": "approved"})

    assert response.status_code == 409
    assert _status(client, imported["id"]) == "draft"


def test_accepting_a_suggestion_drops_the_approval(client: TestClient) -> None:
    imported = _approved_guide(client)
    review = {
        "schemaVersion": 1,
        "guideId": "the_tyger_guide_v1",
        "reviewer": "editor",
        "summary": "A gentler line.",
        "comments": [
            {
                "id": "suggestion_1",
                "targetType": "page",
                "targetId": "day1_page1",
                "field": "title",
                "severity": "suggestion",
                "category": "clarity",
                "comment": "This title could be warmer.",
                "suggestedRevision": "A warmer title",
            }
        ],
    }
    comment = client.post("/api/import/review", json=review).json()["comments"][0]

    assert client.post(f"/api/review-comments/{comment['id']}/accept").status_code == 200

    assert _status(client, imported["id"]) == "in_review"


def test_an_edit_keeps_a_draft_or_a_guide_in_review(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()
    page = imported["sessions"][0]["pages"][0]

    client.patch(f"/api/pages/{page['id']}", json={"title": "A draft edit"})
    assert _status(client, imported["id"]) == "draft"

    client.post(f"/api/guides/{imported['id']}/mark-in-review")
    client.patch(f"/api/pages/{page['id']}", json={"title": "An edit in review"})
    assert _status(client, imported["id"]) == "in_review"


def _review(severity: str = "suggestion", comment_id: str = "note_1") -> dict:
    return {
        "schemaVersion": 1,
        "guideId": "the_tyger_guide_v1",
        "reviewer": "second editor",
        "summary": "Notes from the second editor.",
        "comments": [
            {
                "id": comment_id,
                "targetType": "page",
                "targetId": "day1_page1",
                "field": "title",
                "severity": severity,
                "category": "clarity",
                "comment": "This title could be warmer.",
            }
        ],
    }


def test_approval_needs_the_in_review_step(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()

    refused = client.post(f"/api/guides/{imported['id']}/approve")

    assert refused.status_code == 409 and "Mark the guide in review first" in refused.json()["detail"]
    assert _status(client, imported["id"]) == "draft"
    assert client.post(f"/api/guides/{imported['id']}/mark-in-review", headers=WRITER).json()["status"] == "in_review"
    assert client.post(f"/api/guides/{imported['id']}/approve", headers=APPROVER).json()["status"] == "approved"


def test_approval_needs_every_review_note_closed(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()
    client.post(f"/api/guides/{imported['id']}/mark-in-review", headers=WRITER)
    # Even a suggestion blocks approval until someone closes it.
    first = client.post("/api/import/review", json=_review("suggestion", "note_1")).json()["comments"][0]
    second = client.post("/api/import/review", json=_review("note", "note_2")).json()["comments"][0]

    refused = client.post(f"/api/guides/{imported['id']}/approve", headers=APPROVER)
    assert refused.status_code == 409 and "2 notes are still open" in refused.json()["detail"]

    client.patch(f"/api/review-comments/{first['id']}", json={"status": "resolved"})
    refused = client.post(f"/api/guides/{imported['id']}/approve", headers=APPROVER)
    assert refused.status_code == 409 and "1 note is still open" in refused.json()["detail"]

    client.patch(f"/api/review-comments/{second['id']}", json={"status": "dismissed"})
    assert client.post(f"/api/guides/{imported['id']}/approve", headers=APPROVER).json()["status"] == "approved"


def test_a_new_review_note_sends_an_approved_guide_back_to_review(client: TestClient) -> None:
    imported = _approved_guide(client)

    comment = client.post("/api/import/review", json=_review()).json()["comments"][0]

    assert _status(client, imported["id"]) == "in_review"
    client.patch(f"/api/review-comments/{comment['id']}", json={"status": "resolved"})
    assert client.post(f"/api/guides/{imported['id']}/approve").json()["status"] == "approved"
    # Reopening a note does the same.
    client.patch(f"/api/review-comments/{comment['id']}", json={"status": "open"})
    assert _status(client, imported["id"]) == "in_review"


def test_a_note_on_a_draft_keeps_it_a_draft(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()

    client.post("/api/import/review", json=_review())

    assert _status(client, imported["id"]) == "draft"


def test_notes_can_be_written_in_the_studio(client: TestClient) -> None:
    imported = _approved_guide(client)
    page = imported["sessions"][0]["pages"][0]
    url = f"/api/guides/{imported['id']}/review-comments"

    # The signed-in user signs the note; a name sent with it does not count.
    on_page = client.post(url, json={"targetType": "page", "targetId": page["externalId"], "severity": "warning",
                                     "category": "ux", "comment": "  The heading wraps badly.  ", "reviewer": "Bob"},
                          headers={"X-Studio-Dev-User": "ana@test"})
    on_guide = client.post(url, json={"targetType": "guide", "comment": "Check the pacing of day 3."})

    assert on_page.status_code == 200, on_page.text
    note = on_page.json()
    assert (note["targetType"], note["targetId"], note["comment"], note["reviewer"], note["status"]) == (
        "page", page["externalId"], "The heading wraps badly.", "Ana", "open")
    assert (on_guide.json()["targetId"], on_guide.json()["reviewer"]) == (imported["externalId"], "Admin")
    # A new note sends the approved guide back to review, and blocks approval until closed.
    assert _status(client, imported["id"]) == "in_review"
    assert len(client.get(url).json()) == 2
    assert client.post(f"/api/guides/{imported['id']}/approve").status_code == 409
    for item in (note, on_guide.json()):
        client.patch(f"/api/review-comments/{item['id']}", json={"status": "resolved"})
    assert client.post(f"/api/guides/{imported['id']}/approve").json()["status"] == "approved"


def test_a_note_needs_a_target_in_the_guide(client: TestClient) -> None:
    imported = client.post("/api/import/guide", json=load_example()).json()
    url = f"/api/guides/{imported['id']}/review-comments"

    assert client.post(url, json={"targetType": "page", "targetId": "no_such_page", "comment": "x"}).status_code == 422
    assert client.post(url, json={"targetType": "poem", "comment": "x"}).status_code == 422
    assert client.post(url, json={"targetType": "guide", "comment": ""}).status_code == 422
