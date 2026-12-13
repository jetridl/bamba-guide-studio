# ruff: noqa: F811
"""Reader-text guides: no poem words in the export, and every copyright check blocks approval and publishing.

The edition used here is original text written for Bamba's tests ("The Ladder").
Never put a copyrighted poem in these tests.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_guides import approve, client, load_example  # noqa: F401
from test_journey_publish import folders, publish_poem_file  # noqa: F401
from test_journeys import journey_input

from app.core.config import settings
from app.services.json_schema import validate_json_schema
from app.services.reader_text.edition import build_shape, read_edition, reader_text_issues

EDITION = (Path(__file__).parent / "fixtures/reader_text/poems/synthetic_monologue.txt").read_text(encoding="utf-8")
POEM_ID = "the_ladder"
FIRST = "stanza_1_line_1"


def reader_payload(edition: str = EDITION) -> dict:
    """A clean schemaVersion 3 reader-text input: shape and fingerprint, no words."""
    stanzas, lines, chunks = [], [], []
    for s_index, stanza in enumerate(read_edition(edition), start=1):
        stanza_id = f"stanza_{s_index}"
        stanzas.append({"id": stanza_id, "orderIndex": s_index - 1, "title": None})
        ids = []
        for l_index, _ in enumerate(stanza["lines"], start=1):
            line_id = f"{stanza_id}_line_{l_index}"
            lines.append({"id": line_id, "stanzaId": stanza_id, "orderIndex": len(lines),
                          "stanzaOrderIndex": l_index - 1})
            ids.append(line_id)
        chunks.append({"id": f"chunk_{s_index}", "orderIndex": s_index - 1, "lineIds": ids,
                       "label": f"Stanza {s_index}"})
    built = build_shape(POEM_ID, [line["id"] for line in lines], edition)
    for line in lines:
        line.update(built["lines"][line["id"]])
    page = {"chunkIds": [], "roundType": None, "metadata": {}, "prompt": None}
    return {
        "schemaVersion": 3,
        "guide": {"id": "the_ladder_guide", "poemId": POEM_ID, "title": "The Ladder Guided Plan",
                  "version": 1, "status": "draft", "description": "A short plan for a monologue.", "metadata": {}},
        "poem": {"id": POEM_ID, "title": "The Ladder", "author": "Bamba test text", "year": None, "metadata": {},
                 "textSource": "reader",
                 "readerText": {**built["readerText"], "edition": "Bamba test anthology"}},
        "stanzas": stanzas,
        "lines": lines,
        "chunks": chunks,
        "sessions": [{
            "id": "day_1", "sessionNumber": 1, "title": "A view from a wall", "subtitle": "Day 1",
            "focusSummary": "Meet the speaker.", "orderIndex": 0, "chunkIds": ["chunk_1"], "metadata": {},
            "pages": [
                {**page, "id": "whole", "type": "poem_chunk", "orderIndex": 0, "title": "The whole poem",
                 "bodyMarkdown": "{{poem}}", "metadata": {"scope": "whole_poem"}},
                {**page, "id": "intro", "type": "intro", "orderIndex": 1, "title": "A confession",
                 "bodyMarkdown": "A young speaker explains a small adventure, and keeps something back."},
                {**page, "id": "notes", "type": "commentary", "orderIndex": 2, "title": "Listen",
                 "bodyMarkdown": f"Read {{{{line:{FIRST}}}}} aloud. Notice how the speaker hurries to excuse "
                                 "themself before anyone has asked."},
                {**page, "id": "game", "type": "first_letter_game", "orderIndex": 3, "title": "First letters",
                 "bodyMarkdown": None},
                {**page, "id": "reflect", "type": "reflection", "orderIndex": 4, "title": "Reflect",
                 "bodyMarkdown": None, "prompt": "What do you think the speaker kept?"},
                {**page, "id": "done", "type": "completion", "orderIndex": 5, "title": "Well done",
                 "bodyMarkdown": "You have met the speaker. Come back tomorrow."},
            ],
        }],
    }


def with_page_body(payload: dict, page_id: str, body: str, field: str = "bodyMarkdown") -> dict:
    payload = copy.deepcopy(payload)
    page = next(page for page in payload["sessions"][0]["pages"] if page["id"] == page_id)
    page[field] = body
    return payload


def import_guide(client: TestClient, payload: dict) -> str:
    response = client.post("/api/import/guide", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def put_edition(client: TestClient, guide_id: str, edition: str = EDITION, **extra) -> object:
    return client.put(f"/api/guides/{guide_id}/reader-text",
                      json={"textSource": "reader", "editionText": edition, **extra})


def ready_guide(client: TestClient, payload: dict | None = None) -> str:
    guide_id = import_guide(client, payload or reader_payload())
    assert put_edition(client, guide_id).status_code == 200
    return guide_id


def codes(client: TestClient, guide_id: str) -> set[str]:
    issues = client.get(f"/api/guides/{guide_id}/validate").json()["issues"]
    return {issue["code"] for issue in issues if issue["severity"] == "blocking"}


def one_word_changed(edition: str = EDITION) -> str:
    changed = edition.replace("bus depot", "train depot", 1)
    assert changed != edition
    return changed


@pytest.fixture
def exports(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    exports_dir, guides_dir = tmp_path / "exports/curated_poems", tmp_path / "guides/json"
    exports_dir.mkdir(parents=True)
    guides_dir.mkdir(parents=True)
    monkeypatch.setattr(settings, "published_guides_dir", exports_dir)
    monkeypatch.setattr(settings, "guides_dir", guides_dir)
    return exports_dir, guides_dir


# --- The clean path -----------------------------------------------------------------------


def test_input_is_valid_v3_and_imports_needing_its_edition(client: TestClient) -> None:
    payload = reader_payload()
    assert validate_json_schema(payload, "guided-plan-v3.schema.json") == []
    guide_id = import_guide(client, payload)

    poem = client.get(f"/api/guides/{guide_id}").json()["poem"]
    assert poem["textSource"] == "reader" and poem["editionName"] == "Bamba test anthology"
    assert poem["editionText"] is None
    assert "edition_text_missing" in codes(client, guide_id)
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 409


def test_clean_reader_guide_passes_and_publishes_v3_without_words(
    client: TestClient, exports: tuple[Path, Path]
) -> None:
    exports_dir, _ = exports
    guide_id = ready_guide(client)
    assert codes(client, guide_id) == set()
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 200

    response = client.post(f"/api/guides/{guide_id}/publish")
    assert response.status_code == 200, response.text
    written_text = (exports_dir / response.json()["folder"] / "guided_plan.json").read_text(encoding="utf-8")
    written = json.loads(written_text)
    assert written["schemaVersion"] == 3
    assert validate_json_schema(written, "guided-plan-v3.schema.json") == []
    assert "text" not in written["poem"]
    assert all("text" not in line for line in written["lines"])
    assert written["poem"]["textSource"] == "reader"
    assert written["poem"]["readerText"] == reader_payload()["poem"]["readerText"]
    assert [line["wordCount"] for line in written["lines"]] == [line["wordCount"] for line in reader_payload()["lines"]]
    # No edition line, and no stretch of the poem, is in the published file.
    for line in (line for stanza in read_edition(EDITION) for line in stanza["lines"]):
        assert line not in written_text
    assert reader_text_issues(written, EDITION) == []


def test_edition_text_never_leaves_the_editor(client: TestClient) -> None:
    guide_id = ready_guide(client)
    secret = "the ladder leaning on the Naidoos"
    assert secret in client.get(f"/api/guides/{guide_id}").json()["poem"]["editionText"]
    assert secret not in client.get("/api/guides").text
    assert secret not in client.get(f"/api/guides/{guide_id}/versions").text
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 200
    exported = client.get(f"/api/guides/{guide_id}/export")
    assert exported.status_code == 200
    assert secret not in exported.text and "Naidoos" not in exported.text
    assert "Naidoos" not in client.get("/api/activity").text


def test_bundled_guides_still_export_v2_unchanged(client: TestClient) -> None:
    guide = client.post("/api/import/guide", json=load_example()).json()
    assert guide["poem"]["textSource"] == "bundled"
    assert approve(client, f"/api/guides/{guide['id']}/approve").status_code == 200
    exported = client.get(f"/api/guides/{guide['id']}/export").json()
    assert exported["schemaVersion"] == 2
    assert "textSource" not in exported["poem"] and "readerText" not in exported["poem"]
    assert exported["poem"]["text"] and all(line["text"] for line in exported["lines"])
    assert validate_json_schema(exported, "guided-plan.schema.json") == []


def test_preview_fills_placeholders_from_the_edition(client: TestClient) -> None:
    guide_id = ready_guide(client)
    rendered = client.post(f"/api/guides/{guide_id}/render-placeholders",
                           json={"texts": [f"Say {{{{line:{FIRST}}}}}.", f"{{{{words:{FIRST}:2-3}}}}",
                                           "{{line:nope}}", None]}).json()["texts"]
    assert rendered[0] == "Say I didn’t mean to keep it. Honest. It was there —."
    assert rendered[1] == "didn’t mean"
    assert rendered[2] == "{{line:nope}}" and rendered[3] is None


# --- Edition intake ---------------------------------------------------------------------


def test_edition_that_differs_from_the_fingerprint_is_refused_unless_rebuilt(client: TestClient) -> None:
    guide_id = import_guide(client, reader_payload())
    refused = put_edition(client, guide_id, one_word_changed())
    assert refused.status_code == 409 and refused.json()["detail"]["code"] == "reader_text_stale"
    assert client.get(f"/api/guides/{guide_id}").json()["poem"]["editionText"] is None

    rebuilt = put_edition(client, guide_id, one_word_changed(), rebuildFingerprint=True)
    assert rebuilt.status_code == 200
    assert codes(client, guide_id) == set()
    exported = client.get(f"/api/guides/{guide_id}/validate").json()
    assert exported["valid"] is True


def test_edition_must_fit_the_lines(client: TestClient) -> None:
    guide_id = import_guide(client, reader_payload())
    shorter = put_edition(client, guide_id, EDITION.rsplit("\n", 2)[0])
    assert shorter.status_code == 422 and shorter.json()["detail"]["code"] == "edition_line_count"
    wordless = EDITION.replace("the whole street with its washing out like flags.", "— 16 —")
    unusable = put_edition(client, guide_id, wordless, rebuildFingerprint=True)
    assert unusable.status_code == 422 and unusable.json()["detail"]["code"] == "edition_unusable"


@pytest.mark.parametrize("url", ["http://www.poetryfoundation.org/poems/1", "https://example.com/poems/1",
                                 "https://poetryfoundation.org.evil.test/poems/1"])
def test_source_link_must_be_https_on_the_allowlist(client: TestClient, url: str) -> None:
    guide_id = import_guide(client, reader_payload())
    response = client.put(f"/api/guides/{guide_id}/reader-text",
                          json={"textSource": "reader", "sourceLink": {"url": url, "label": "Source"}})
    assert response.status_code == 422 and response.json()["detail"]["code"] == "source_link_host"
    allowed = client.put(f"/api/guides/{guide_id}/reader-text", json={
        "textSource": "reader",
        "sourceLink": {"url": "https://www.poetryfoundation.org/poems/1", "label": "Poetry Foundation"}})
    assert allowed.status_code == 200
    assert allowed.json()["poem"]["sourceLink"]["label"] == "Poetry Foundation"


def test_a_new_input_without_a_source_link_keeps_the_one_set_in_the_studio(client: TestClient) -> None:
    guide_id = import_guide(client, reader_payload())
    link = {"url": "https://www.poetryfoundation.org/poems/1", "label": "Poetry Foundation"}
    assert client.put(f"/api/guides/{guide_id}/reader-text",
                      json={"textSource": "reader", "sourceLink": link}).status_code == 200
    newer = reader_payload()
    newer["guide"]["version"] = 2
    assert import_guide(client, newer) == guide_id
    assert client.get(f"/api/guides/{guide_id}").json()["poem"]["sourceLink"] == link

    other = {"url": "https://www.poetryfoundation.org/poems/2", "label": "Poetry Foundation"}
    newest = reader_payload()
    newest["guide"]["version"] = 3
    newest["poem"]["readerText"]["sourceLink"] = other
    assert import_guide(client, newest) == guide_id
    assert client.get(f"/api/guides/{guide_id}").json()["poem"]["sourceLink"] == other


def test_refresh_with_an_edition_one_word_different_reports_reader_text_stale(client: TestClient) -> None:
    guide_id = ready_guide(client)
    # A new input whose fingerprint describes a different edition.
    newer = reader_payload(one_word_changed())
    newer["guide"]["version"] = 2
    assert import_guide(client, newer) == guide_id
    assert "reader_text_stale" in codes(client, guide_id)


def test_refresh_with_a_different_line_count_reports_edition_line_count(client: TestClient) -> None:
    guide_id = ready_guide(client)
    assert import_guide(client, reader_payload(EDITION.rsplit("\n", 2)[0])) == guide_id
    assert "edition_line_count" in codes(client, guide_id)


def test_reader_input_with_text_is_refused(client: TestClient) -> None:
    payload = reader_payload()
    payload["lines"][0]["text"] = "words"
    assert client.post("/api/import/guide", json=payload).status_code == 422
    payload = reader_payload()
    payload["poem"]["text"] = "words"
    assert client.post("/api/import/guide", json=payload).status_code == 422


# --- Each blocking code -----------------------------------------------------------------


QUOTE_CASES = {
    "four words": ("notes", "The speaker remembers the bus depot, the mine dump far below.", True),
    "three words": ("notes", "The speaker remembers the bus depot from above.", False),
    "quote marks and capitals": ("notes", "He says “Up I Went! You’d” and laughs.", True),
    "dashes and punctuation": ("notes", "Think of it: a view — a sky — the colour.", True),
    "hyphenation": ("notes", "See the bus-depot, the mine from the wall.", True),
    "in a session title": ("session", "Up I went, you'd think", True),
    "in metadata": ("metadata", "and something in me said", True),
}


@pytest.mark.parametrize("case", QUOTE_CASES, ids=list(QUOTE_CASES))
def test_quotes_poem(client: TestClient, case: str) -> None:
    where, text, blocked = QUOTE_CASES[case]
    payload = reader_payload()
    if where == "session":
        payload["sessions"][0]["title"] = text
    elif where == "metadata":
        payload["guide"]["metadata"] = {"note": text}
    else:
        payload = with_page_body(payload, where, text)
    guide_id = ready_guide(client, payload)
    assert ("quotes_poem" in codes(client, guide_id)) is blocked


def test_the_poem_title_may_be_named(client: TestClient) -> None:
    payload = reader_payload()
    payload["poem"]["title"] = "The Whole Street With Its Washing"
    payload = with_page_body(payload, "notes", "In The Whole Street With Its Washing, a child climbs.")
    guide_id = ready_guide(client, payload)
    assert "quotes_poem" not in codes(client, guide_id)


PAGE_CASES = {
    "whole_poem_body": ("whole", "{{poem}} and more", "bodyMarkdown"),
    "placeholder_unknown_line": ("notes", "Look at {{line:stanza_9_line_9}} closely, please.", "bodyMarkdown"),
    "placeholder_range": ("notes", "Read {{lines:stanza_1_line_3..stanza_1_line_1}} now.", "bodyMarkdown"),
    "placeholder_poem_field": ("notes", "{{poem}}", "title"),
    "placeholder_malformed": ("notes", "Read {{lin:stanza_1_line_1}} now, slowly.", "bodyMarkdown"),
    "initials_key": ("notes", "Try this: I d m t k i H I w t", "bodyMarkdown"),
}


@pytest.mark.parametrize("code", PAGE_CASES)
def test_page_checks_block(client: TestClient, code: str) -> None:
    page_id, text, field = PAGE_CASES[code]
    guide_id = ready_guide(client, with_page_body(reader_payload(), page_id, text, field))
    assert code in codes(client, guide_id)
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 409


def test_word_range_beyond_the_line_blocks(client: TestClient) -> None:
    guide_id = ready_guide(client, with_page_body(reader_payload(), "notes", f"Read {{{{words:{FIRST}:3-40}}}}."))
    assert "placeholder_range" in codes(client, guide_id)


def test_missing_edition_name_fails_the_schema(client: TestClient) -> None:
    guide_id = ready_guide(client)
    response = client.put(f"/api/guides/{guide_id}/reader-text", json={"textSource": "reader", "editionName": ""})
    assert response.status_code == 200
    assert {"edition_name_missing", "schema"} <= codes(client, guide_id)


def test_source_link_host_is_checked_on_the_payload() -> None:
    plan = reader_payload()
    plan["poem"]["readerText"]["sourceLink"] = {"url": "https://example.com/poem", "label": "Elsewhere"}
    assert {issue["code"] for issue in reader_text_issues(plan, EDITION)} == {"source_link_host"}


def test_text_and_stale_shape_in_a_payload_are_caught() -> None:
    plan = reader_payload()
    plan["poem"]["text"] = "words"
    plan["lines"][0]["text"] = "words"
    plan["lines"][1]["wordCount"] += 1
    found = {issue["code"] for issue in reader_text_issues(plan, EDITION)}
    assert {"poem_text_present", "line_text_present", "line_shape_stale"} <= found
    plan = reader_payload()
    plan["poem"]["readerText"]["sha256"] = "0" * 64
    assert {issue["code"] for issue in reader_text_issues(plan, EDITION)} == {"reader_text_stale"}
    lines = [line for stanza in read_edition(EDITION) for line in stanza["lines"]]
    lines[3] = "— 4 —"
    assert {issue["code"] for issue in reader_text_issues(plan, "\n".join(lines))} == {"edition_unusable"}


def test_publish_refuses_a_payload_with_text(client: TestClient, exports: tuple[Path, Path],
                                             monkeypatch: pytest.MonkeyPatch) -> None:
    from app.services import export_service

    guide_id = ready_guide(client)
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 200
    original = export_service._reader_text_plan

    def leaky(guide):
        plan = original(guide)
        plan["lines"][0]["text"] = "I didn’t mean to keep it."
        return plan

    monkeypatch.setattr(export_service, "_reader_text_plan", leaky)
    response = client.post(f"/api/guides/{guide_id}/publish")
    assert response.status_code == 409
    assert not list(exports[0].glob("*/guided_plan.json"))


# --- Journeys -----------------------------------------------------------------------------


def test_journey_note_quoting_a_reader_poem_blocks_publish(client: TestClient, folders: dict[str, Path]) -> None:
    guide_id = ready_guide(client)
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 200
    publish_poem_file(folders, POEM_ID)
    data = journey_input(POEM_ID)
    data["poems"][0]["note"] = ["Picture the whole street with its washing out."]
    journey = client.post("/api/journeys", json=data).json()

    issues = client.get(f"/api/journeys/{journey['id']}/validate").json()["issues"]
    assert "journey_quotes_poem" in {issue["code"] for issue in issues}
    assert approve(client, f"/api/journeys/{journey['id']}/approve").status_code == 409
    assert client.post(f"/api/journeys/{journey['id']}/publish").status_code == 409

    data["poems"][0]["note"] = ["Picture a street of washing seen from a wall."]
    client.put(f"/api/journeys/{journey['id']}", json=data)
    issues = client.get(f"/api/journeys/{journey['id']}/validate").json()["issues"]
    assert "journey_quotes_poem" not in {issue["code"] for issue in issues}


@pytest.mark.parametrize("url", [
    "https://allpoetry.com/poem/8498499-Mirror-by-Sylvia-Plath",
    "https://www.poemhunter.com/poem/stealing-7/",
    "https://www.poetryinternational.com/nl/poets-poems/poems/poem/103-12592_CROSSING-OVER",
    "https://www.scottishpoetrylibrary.org.uk/poem/oom-piet/",
    "https://www.aflitrica.co.za/wp-content/uploads/Things-Fall-Apart/TFA-The-Herb-Garden.pdf#page=1",
    "https://a.kwikweb.co.za/admincollege/photos/poem.pdf#page=1",
    "https://www.englishexperience.co.za/wp-content/uploads/poetry.pdf#page=60",
    "https://duxburytutors.co.za/wp-content/uploads/insert.pdf#page=5",
    "https://www.eisteddfod.co.za/Prospectus2020/poetry.pdf#page=27",
])
def test_direct_poem_sources_survive_private_edition_save(client: TestClient, url: str) -> None:
    guide_id = import_guide(client, reader_payload())
    response = client.put(f"/api/guides/{guide_id}/reader-text", json={
        "textSource": "reader", "sourceLink": {"url": url, "label": "Poem source"},
    })
    assert response.status_code == 200
    assert response.json()["poem"]["sourceLink"] == {"url": url, "label": "Poem source"}
