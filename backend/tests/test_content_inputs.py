# ruff: noqa: F811
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_content_repository import git, repository  # noqa: F401
from test_guides import ROOT, approve, client  # noqa: F401

from app.core.config import settings
from app.services import content_repository as publisher
from app.services.content_inputs import input_cover

SLUG = "william-blake--the-tyger"
INPUT = f"inputs/guides/{SLUG}/guided_plan.json"


@pytest.fixture
def editor(repository: tuple[Path, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    remote, _ = repository
    monkeypatch.setattr(settings, "journeys_dir", tmp_path / "draft-journeys")
    monkeypatch.setattr(settings, "content_inputs_dir", None)
    assert publisher.sync_content()["state"] == "synced"
    checkout = tmp_path / "editor"
    checkout.mkdir()
    git(checkout, "clone", str(remote), ".")
    git(checkout, "config", "user.name", "Content editor")
    git(checkout, "config", "user.email", "editor@example.test")
    return checkout


def draft(version: int = 3) -> dict:
    data = json.loads((ROOT / "exports/curated_poems" / SLUG / "guided_plan.json").read_text())
    data["guide"].update(version=version, status="in_review", description=f"Editorial version {version}.")
    return data


def push(editor: Path, data: dict, filename: str = INPUT) -> str:
    path = editor / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))
    git(editor, "add", "--all")
    git(editor, "commit", "-m", "Update input drafts")
    git(editor, "push", "origin", "main")
    return git(editor, "rev-parse", "HEAD")


def test_refresh_fetches_new_commits_and_preserves_versions(client: TestClient, editor: Path) -> None:
    revision = push(editor, draft())
    response = client.post("/api/guides/refresh")
    assert response.status_code == 200, response.text
    assert response.json()["sourceRevision"] == revision
    assert response.json()["failed"] == []
    guide = client.get("/api/guides").json()[0]
    guide_id = guide["id"]
    assert guide["contentVersion"] == 3
    assert guide["status"] == "draft"
    assert client.post("/api/guides/refresh").json()["loaded"] == []

    revision = push(editor, draft(4))
    assert client.post("/api/guides/refresh").json()["sourceRevision"] == revision
    latest = client.get(f"/api/guides/{guide_id}").json()
    assert latest["contentVersion"] == 4
    versions = client.get(f"/api/guides/{guide_id}/versions").json()
    assert {item["version"] for item in versions} >= {0, 3, 4}
    assert publisher.sync_content()["state"] == "synced"
    # The export publisher can push back without changing agent-authored inputs.
    remote_data = json.loads(git(Path(settings.content_repository), "show", f"main:{INPUT}"))
    assert remote_data == draft(4)


def test_changed_version_is_reported_without_replacing_studio_work(client: TestClient, editor: Path) -> None:
    push(editor, draft())
    assert client.post("/api/guides/refresh").json()["failed"] == []
    guide = client.get("/api/guides").json()[0]
    changed = draft()
    changed["guide"]["description"] = "Different words under the same version."
    push(editor, changed)
    result = client.post("/api/guides/refresh").json()
    assert result["failed"] == [SLUG]
    assert "higher version" in result["problems"][0]
    assert client.get(f"/api/guides/{guide['id']}").json()["description"] == draft()["guide"]["description"]


def test_remote_approval_cannot_bypass_studio_review(client: TestClient, editor: Path) -> None:
    data = draft()
    data["guide"]["status"] = "approved"
    push(editor, data)
    result = client.post("/api/guides/refresh").json()
    assert result["failed"] == [SLUG]
    assert "approval happens in Studio" in result["problems"][0]
    assert client.get("/api/guides").json() == []


def test_incoming_collision_preserves_a_human_edit(client: TestClient, editor: Path) -> None:
    push(editor, draft())
    assert client.post('/api/guides/refresh').json()['failed'] == []
    guide = client.get('/api/guides').json()[0]
    response = client.patch(f"/api/guides/{guide['id']}", json={'description': 'A human revision in Studio.'})
    assert response.json()['contentVersion'] == 4
    push(editor, draft(4))
    result = client.post('/api/guides/refresh').json()
    assert result['failed'] == [SLUG]
    assert 'version 4' in result['problems'][0]
    assert client.get(f"/api/guides/{guide['id']}").json()['description'] == 'A human revision in Studio.'


def test_export_push_race_retries_without_losing_concurrent_inputs(
    client: TestClient, editor: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    push(editor, draft())
    original = publisher._git
    raced = False

    def race(checkout: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
        nonlocal raced
        if args[0] == 'push' and not raced:
            raced = True
            push(editor, draft(4))
        return original(checkout, *args, check=check)

    monkeypatch.setattr(publisher, '_git', race)
    # Change an export so that the first push races with a new input commit.
    plan = settings.published_guides_dir / SLUG / 'guided_plan.json'
    data = json.loads(plan.read_text())
    data['guide']['version'] += 1
    plan.write_text(json.dumps(data))
    assert publisher.sync_content()['state'] == 'pending'
    assert publisher.sync_content()['state'] == 'synced'
    assert json.loads(git(Path(settings.content_repository), 'show', f'main:{INPUT}')) == draft(4)
    assert json.loads(git(Path(settings.content_repository), 'show',
                          f'main:exports/curated_poems/{SLUG}/guided_plan.json')) == data


def test_fetch_failure_does_not_import_stale_files(
    client: TestClient, editor: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    push(editor, draft())
    assert client.post("/api/guides/refresh").status_code == 200
    before = client.get("/api/guides").json()
    monkeypatch.setattr(settings, "content_repository", str(editor / "unavailable"))
    result = client.post("/api/guides/refresh")
    assert result.status_code == 503
    assert "Could not fetch the latest drafts" in result.json()["detail"]
    assert client.get("/api/guides").json() == before


def test_artwork_is_fixed_at_import_and_export_preserves_newer_inputs(client: TestClient, editor: Path) -> None:
    first_cover = (ROOT / "exports/curated_poems/alfred-lord-tennyson--the-eagle/cover.png").read_bytes()
    image = editor / "inputs/guides" / SLUG / "cover.png"
    image.parent.mkdir(parents=True)
    image.write_bytes(first_cover)
    push(editor, draft())
    assert client.post("/api/guides/refresh").json()["failed"] == []
    guide = client.get("/api/guides").json()[0]
    # A newer push has not been refreshed or reviewed yet.
    image.write_bytes((ROOT / "exports/curated_poems" / SLUG / "cover.png").read_bytes())
    push(editor, draft(4))
    assert approve(client, f"/api/guides/{guide['id']}/approve").status_code == 200
    response = client.post(f"/api/guides/{guide['id']}/publish")
    assert response.status_code == 200, response.text
    assert response.json()["sync"]["state"] == "synced"
    target = settings.published_guides_dir / SLUG / "cover.png"
    assert target.read_bytes() == first_cover
    assert json.loads(git(Path(settings.content_repository), "show", f"main:{INPUT}")) == draft(4)


def test_failed_json_save_restores_the_previous_published_cover(
    client: TestClient, editor: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.services import publish_service

    published = settings.published_guides_dir / SLUG
    previous_cover = (published / 'cover.png').read_bytes()
    previous_json = (published / 'guided_plan.json').read_bytes()
    image = editor / 'inputs/guides' / SLUG / 'cover.png'
    image.parent.mkdir(parents=True)
    image.write_bytes((ROOT / 'exports/curated_poems/alfred-lord-tennyson--the-eagle/cover.png').read_bytes())
    push(editor, draft())
    assert client.post('/api/guides/refresh').json()['failed'] == []
    guide = client.get('/api/guides').json()[0]
    assert approve(client, f"/api/guides/{guide['id']}/approve").status_code == 200

    def full_disk(*_: object) -> None:
        raise OSError('No space left for JSON')

    monkeypatch.setattr(publish_service, '_write_atomically', full_disk)
    assert client.post(f"/api/guides/{guide['id']}/publish").status_code == 500
    assert (published / 'cover.png').read_bytes() == previous_cover
    assert (published / 'guided_plan.json').read_bytes() == previous_json


def journey_draft() -> dict:
    return {"schemaVersion": 1, "journey": {"id": "first-encounter", "version": 1, "status": "draft",
            "title": "A first encounter", "subtitle": "Looking closely", "curator": "Bamba",
            "introduction": ["A creature before us."], "closing": ["A question to keep."],
            "coverImage": {"path": "cover.png", "alt": "A creature in the forest."}},
            "poems": [{"poemId": "the_tyger", "note": ["Begin in the dark."]}]}


def test_journey_refresh_loads_its_new_poems_and_publishes_cached_cover(client: TestClient, editor: Path) -> None:
    push(editor, draft())
    folder = editor / "inputs/journeys/first-encounter"
    folder.mkdir(parents=True)
    cover = ROOT / "exports/curated_poems" / SLUG / "cover.png"
    shutil.copyfile(cover, folder / "cover.png")
    push(editor, journey_draft(), "inputs/journeys/first-encounter/journey.json")
    response = client.post("/api/journeys/refresh")
    assert response.status_code == 200, response.text
    assert response.json()["failed"] == []
    assert client.post("/api/journeys/refresh").json()["loaded"] == []
    journey = client.get("/api/journeys").json()[0]
    guide = client.get("/api/guides").json()[0]
    assert journey["poems"][0]["poemId"] == "the_tyger"
    assert journey["status"] == "draft"
    assert approve(client, f"/api/guides/{guide['id']}/approve").status_code == 200
    assert client.post(f"/api/guides/{guide['id']}/publish").status_code == 200
    assert approve(client, f"/api/journeys/{journey['id']}/approve").status_code == 200
    response = client.post(f"/api/journeys/{journey['id']}/publish")
    assert response.status_code == 200, response.text
    assert response.json()["sync"]["state"] == "synced"
    assert (settings.published_journeys_dir / "first-encounter/cover.png").read_bytes() == cover.read_bytes()


def test_repository_symlinks_cannot_read_outside_inputs(client: TestClient, editor: Path) -> None:
    target = editor / "inputs/guides" / SLUG
    target.parent.mkdir(parents=True)
    target.symlink_to("../../../exports/curated_poems/" + SLUG)
    push(editor, journey_draft(), "inputs/journeys/first-encounter/journey.json")
    response = client.post("/api/guides/refresh")
    assert response.status_code == 409
    assert "symbolic links" in response.json()["detail"]
    assert client.get("/api/guides").json() == []


def test_local_inputs_do_not_enable_laptop_publishing(
    client: TestClient, editor: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    push(editor, draft())
    monkeypatch.setattr(settings, "content_sync_enabled", False)
    monkeypatch.setattr(settings, "content_inputs_dir", editor / "inputs")
    monkeypatch.setattr(settings, "content_repository", "no-network-needed")
    response = client.post("/api/guides/refresh")
    assert response.status_code == 200, response.text
    assert response.json()["failed"] == []
    assert response.json()["sourceRevision"] is None
    assert publisher.sync_content()["state"] == "disabled"
    assert input_cover("guides", "the_tyger_guide_v1", 3, "cover.png").is_file()


def test_refresh_loads_a_reader_text_input_and_checks_the_stored_edition(client: TestClient, editor: Path) -> None:
    from test_reader_text import EDITION, one_word_changed, reader_payload

    data = reader_payload()
    data["guide"]["status"] = "in_review"
    push(editor, data, "inputs/guides/bamba-test-text--the-ladder/guided_plan.json")
    result = client.post("/api/guides/refresh").json()
    assert result["failed"] == [], result
    guide = next(item for item in client.get("/api/guides").json() if item["externalId"] == "the_ladder_guide")
    assert guide["textSource"] == "reader"
    assert client.put(f"/api/guides/{guide['id']}/reader-text",
                      json={"textSource": "reader", "editionText": EDITION}).status_code == 200

    newer = reader_payload(one_word_changed())
    newer["guide"].update(version=2, status="in_review")
    push(editor, newer, "inputs/guides/bamba-test-text--the-ladder/guided_plan.json")
    assert client.post("/api/guides/refresh").json()["failed"] == []
    issues = client.get(f"/api/guides/{guide['id']}/validate").json()["issues"]
    assert "reader_text_stale" in {issue["code"] for issue in issues}
