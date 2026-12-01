# ruff: noqa: F811
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_guides import ROOT, client, load_example, approve  # noqa: F401

from app.core.config import settings
from app.services.json_schema import validate_json_schema
from app.services.publish_service import folder_name

PUBLISHED = ROOT / "exports/curated_poems"
TYGER = "william-blake--the-tyger"


def _tyger_fixture() -> dict:
    """Version-flow tests start at 1 independently of the live catalogue."""
    payload = json.loads((PUBLISHED / TYGER / "guided_plan.json").read_text())
    payload["guide"]["version"] = 1
    return payload


@pytest.fixture
def dirs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path]:
    exports_dir, guides_dir = tmp_path / "exports/curated_poems", tmp_path / "guides/json"
    exports_dir.mkdir(parents=True)
    guides_dir.mkdir(parents=True)
    monkeypatch.setattr(settings, "published_guides_dir", exports_dir)
    monkeypatch.setattr(settings, "guides_dir", guides_dir)
    return exports_dir, guides_dir


def _import_and_approve(client: TestClient, payload: dict) -> str:
    imported = client.post("/api/import/guide", json=payload)
    assert imported.status_code == 200, imported.text
    guide_id = imported.json()["id"]
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 200
    return guide_id


def test_folder_names_match_the_published_convention() -> None:
    for path in PUBLISHED.glob("*/guided_plan.json"):
        poem = json.loads(path.read_text())["poem"]
        assert folder_name(poem["author"], poem["title"]) == path.parent.name


def test_publish_new_guide_writes_file_and_link(client: TestClient, dirs: tuple[Path, Path]) -> None:
    exports_dir, guides_dir = dirs
    guide_id = _import_and_approve(client, load_example())

    response = client.post(f"/api/guides/{guide_id}/publish")

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["created"] is True and result["warnings"] == []
    plan = exports_dir / result["folder"] / "guided_plan.json"
    written = json.loads(plan.read_text())
    assert validate_json_schema(written, "guided-plan.schema.json") == []
    assert written["guide"]["status"] == "exported"
    assert plan.read_text().endswith("}\n")
    link = guides_dir / f"{result['folder']}.json"
    assert link.is_symlink() and not os.path.isabs(os.readlink(link))
    assert link.read_bytes() == plan.read_bytes()
    assert client.get(f"/api/guides/{guide_id}").json()["status"] == "exported"


def test_publish_existing_guide_updates_its_folder_and_replaces_its_draft(
    client: TestClient, dirs: tuple[Path, Path]
) -> None:
    exports_dir, guides_dir = dirs
    source = _tyger_fixture()
    # The canonical file sits under a different folder name: publish must find it by ID.
    (exports_dir / "renamed").mkdir()
    (exports_dir / "renamed/guided_plan.json").write_text(json.dumps(source))
    shutil.copyfile(PUBLISHED / TYGER / "cover.png", exports_dir / "renamed/cover.png")
    (guides_dir / "renamed.json").write_text(json.dumps(source))  # an unlinked draft copy
    guide_id = _import_and_approve(client, source)
    # The edit moves the published version 1 on to version 2, which needs approval.
    edited = client.patch(f"/api/guides/{guide_id}", json={"title": "The Tyger, revised"}).json()
    assert (edited["contentVersion"], edited["status"]) == (2, "in_review")
    approve(client, f"/api/guides/{guide_id}/approve")

    result = client.post(f"/api/guides/{guide_id}/publish").json()

    assert (result["folder"], result["created"], result["warnings"]) == ("renamed", False, [])
    written = json.loads((exports_dir / "renamed/guided_plan.json").read_text())
    assert written["guide"]["title"] == "The Tyger, revised"
    assert written["guide"]["version"] == 2
    for key in ["stanzas", "lines", "chunks"]:
        assert written[key] == source[key]
    assert (guides_dir / "renamed.json").is_symlink()
    assert not (exports_dir / TYGER).exists()


def test_publish_keeps_a_different_draft_and_warns(client: TestClient, dirs: tuple[Path, Path]) -> None:
    exports_dir, guides_dir = dirs
    guide_id = _import_and_approve(client, load_example())
    folder = client.post(f"/api/guides/{guide_id}/publish").json()["folder"]
    client.patch(f"/api/guides/{guide_id}", json={"title": "A second version"})
    approve(client, f"/api/guides/{guide_id}/approve")
    (guides_dir / f"{folder}.json").unlink()
    other = {"guide": {"id": "someone_else"}, "poem": {"id": "another_poem"}}
    (guides_dir / f"{folder}.json").write_text(json.dumps(other))

    result = client.post(f"/api/guides/{guide_id}/publish").json()

    assert result["link"] is None and len(result["warnings"]) == 1
    assert json.loads((guides_dir / f"{folder}.json").read_text()) == other


def test_publish_refuses_a_folder_that_holds_another_guide(client: TestClient, dirs: tuple[Path, Path]) -> None:
    exports_dir, _ = dirs
    payload = load_example()
    guide_id = _import_and_approve(client, payload)
    folder = folder_name(payload["poem"]["author"], payload["poem"]["title"])
    (exports_dir / folder).mkdir()
    other = '{"guide": {"id": "other"}, "poem": {"id": "other"}}'
    (exports_dir / folder / "guided_plan.json").write_text(other)

    response = client.post(f"/api/guides/{guide_id}/publish")

    assert response.status_code == 409
    assert (exports_dir / folder / "guided_plan.json").read_text() == other
    assert client.get(f"/api/guides/{guide_id}").json()["status"] == "approved"


def test_publish_requires_approval(client: TestClient, dirs: tuple[Path, Path]) -> None:
    exports_dir, guides_dir = dirs
    guide_id = client.post("/api/import/guide", json=load_example()).json()["id"]

    assert client.post(f"/api/guides/{guide_id}/publish").status_code == 409
    assert list(exports_dir.iterdir()) == [] and list(guides_dir.iterdir()) == []


def test_write_failure_keeps_status(client: TestClient, dirs: tuple[Path, Path], monkeypatch: pytest.MonkeyPatch,
                                    tmp_path: Path) -> None:
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("")
    monkeypatch.setattr(settings, "published_guides_dir", blocker)
    guide_id = _import_and_approve(client, load_example())

    response = client.post(f"/api/guides/{guide_id}/publish")

    assert response.status_code == 500
    assert "Could not write" in response.json()["detail"]
    assert client.get(f"/api/guides/{guide_id}").json()["status"] == "approved"


def _publish_tyger(client: TestClient, dirs: tuple[Path, Path]) -> tuple[str, Path]:
    exports_dir, _ = dirs
    (exports_dir / TYGER).mkdir()
    source = _tyger_fixture()
    (exports_dir / TYGER / "guided_plan.json").write_text(json.dumps(source))
    shutil.copyfile(PUBLISHED / TYGER / "cover.png", exports_dir / TYGER / "cover.png")
    return _import_and_approve(client, source), exports_dir / TYGER / "guided_plan.json"


def test_published_version_cannot_be_published_again(client: TestClient, dirs: tuple[Path, Path]) -> None:
    # The app's file lacks the chunkIds and roundType values Studio fills in. That is not a change.
    guide_id, plan = _publish_tyger(client, dirs)
    before = plan.read_text()

    response = client.post(f"/api/guides/{guide_id}/publish")

    assert response.status_code == 409
    assert "Version 1 is published already" in response.json()["detail"]
    assert "start version 2" in response.json()["detail"]
    assert plan.read_text() == before
    assert client.get(f"/api/guides/{guide_id}").json()["publishedVersion"] == 1

    client.patch(f"/api/guides/{guide_id}", json={"title": "The Tyger, revised"})
    # The new version needs its own approval.
    assert client.post(f"/api/guides/{guide_id}/publish").status_code == 409
    approve(client, f"/api/guides/{guide_id}/approve")
    assert client.post(f"/api/guides/{guide_id}/publish").status_code == 200
    assert client.get(f"/api/guides/{guide_id}").json()["publishedVersion"] == 2
    versions = client.get(f"/api/guides/{guide_id}/versions").json()
    assert [(item["versionLabel"], item["status"]) for item in versions] == [("latest", "exported"), ("v2", "exported")]


def test_an_edit_to_a_published_guide_starts_the_next_version(client: TestClient, dirs: tuple[Path, Path]) -> None:
    guide_id, plan = _publish_tyger(client, dirs)
    before = plan.read_text()
    assert client.get(f"/api/guides/{guide_id}").json()["versionFixed"] is True

    first = client.patch(f"/api/guides/{guide_id}", json={"title": "The Tyger, revised"}).json()
    # Further edits stay on the new version: it is not published yet.
    second = client.patch(f"/api/guides/{guide_id}", json={"description": "Again"}).json()

    assert (first["contentVersion"], first["status"]) == (2, "in_review")
    assert (second["contentVersion"], second["versionFixed"]) == (2, False)
    assert plan.read_text() == before
    assert client.post(f"/api/guides/{guide_id}/publish").status_code == 409
    assert approve(client, f"/api/guides/{guide_id}/approve").status_code == 200
    assert client.post(f"/api/guides/{guide_id}/publish").status_code == 200
    written = json.loads(plan.read_text())
    assert (written["guide"]["title"], written["guide"]["version"]) == ("The Tyger, revised", 2)
    assert client.get(f"/api/guides/{guide_id}").json()["versionFixed"] is True


def test_a_page_edit_starts_the_next_version_too(client: TestClient, dirs: tuple[Path, Path]) -> None:
    guide_id, _ = _publish_tyger(client, dirs)
    page = client.get(f"/api/guides/{guide_id}").json()["sessions"][0]["pages"][0]

    client.patch(f"/api/pages/{page['id']}", json={"bodyMarkdown": "New words."})

    guide = client.get(f"/api/guides/{guide_id}").json()
    assert (guide["contentVersion"], guide["status"]) == (2, "in_review")


def test_published_version_never_goes_down(client: TestClient, dirs: tuple[Path, Path]) -> None:
    guide_id, plan = _publish_tyger(client, dirs)
    newer = json.loads(plan.read_text())
    newer["guide"]["version"] = 5
    plan.write_text(json.dumps(newer))

    response = client.post(f"/api/guides/{guide_id}/publish")

    assert response.status_code == 409
    assert "never replaced" in response.json()["detail"] and "start version 6" in response.json()["detail"]
    assert json.loads(plan.read_text())["guide"]["version"] == 5

    # An edit moves the guide above the version in exports/.
    assert client.patch(f"/api/guides/{guide_id}", json={"title": "Newer"}).json()["contentVersion"] == 6


def test_the_editor_cannot_set_the_version(client: TestClient, dirs: tuple[Path, Path]) -> None:
    guide_id, _ = _publish_tyger(client, dirs)

    for number in (3, 0, 2):
        assert client.patch(f"/api/guides/{guide_id}", json={"contentVersion": number}).status_code in {409, 422}
    guide = client.get(f"/api/guides/{guide_id}").json()
    assert (guide["contentVersion"], guide["status"]) == (1, "exported")


def test_saved_version_cannot_be_published(client: TestClient, dirs: tuple[Path, Path]) -> None:
    guide_id, _ = _publish_tyger(client, dirs)
    client.patch(f"/api/guides/{guide_id}", json={"title": "The Tyger, revised"})
    approve(client, f"/api/guides/{guide_id}/approve")
    assert client.post(f"/api/guides/{guide_id}/publish").status_code == 200
    saved = client.get(f"/api/guides/{guide_id}/versions").json()[1]

    assert client.post(f"/api/guides/{saved['id']}/publish").status_code == 409


def test_list_shows_a_newer_unpublished_version(client: TestClient, dirs: tuple[Path, Path]) -> None:
    guide_id, _ = _publish_tyger(client, dirs)

    def summary() -> dict:
        return client.get("/api/guides").json()[0]

    assert (summary()["publishedVersion"], summary()["newerVersion"]) == (1, None)
    client.patch(f"/api/guides/{guide_id}", json={"title": "The Tyger, revised"})
    assert (summary()["publishedVersion"], summary()["newerVersion"]) == (1, 2)
    approve(client, f"/api/guides/{guide_id}/approve")
    assert client.post(f"/api/guides/{guide_id}/publish").status_code == 200
    assert (summary()["publishedVersion"], summary()["newerVersion"]) == (2, None)


def test_unpublished_guide_has_no_newer_version(client: TestClient, dirs: tuple[Path, Path]) -> None:
    _import_and_approve(client, load_example())

    guide = client.get("/api/guides").json()[0]

    assert (guide["publishedVersion"], guide["newerVersion"]) == (None, None)


def test_a_closed_note_on_a_published_version_returns_it_to_exported(
    client: TestClient, dirs: tuple[Path, Path]
) -> None:
    guide_id, _ = _publish_tyger(client, dirs)
    note = client.post(f"/api/guides/{guide_id}/review-comments",
                       json={"targetType": "guide", "comment": "Check the layout."}).json()
    assert client.get(f"/api/guides/{guide_id}").json()["status"] == "in_review"

    client.patch(f"/api/review-comments/{note['id']}", json={"status": "resolved"})
    approved = client.post(f"/api/guides/{guide_id}/approve").json()

    assert (approved["status"], approved["contentVersion"]) == ("exported", 1)
