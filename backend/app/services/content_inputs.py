"""Read agent-authored repository inputs without publishing or replacing Studio edits.

The input checkout is disposable and separate from the export publisher's cache.
Validated file versions and their artwork are retained before import, so another
Refresh cannot change artwork belonging to a version already under review.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.services.content_repository import _git, publication_lock, repository_checkout
from app.services.guide_versions import comparable as guide_content
from app.services.journey_loader import JourneyLoadReport, load_journey_file, load_journey_folders
from app.services.journey_versions import comparable as journey_content
from app.services.json_schema import guide_schema_name, validate_json_schema
from app.services.published_guides import LoadReport, load_guide_files, load_guide_folder

logger = logging.getLogger(__name__)
FILES = {"guides": "guided_plan.json", "journeys": "journey.json"}


def _input_root() -> tuple[Path | None, str | None]:
    if not settings.content_sync_enabled:
        return settings.content_inputs_dir, None
    try:
        checkout = repository_checkout("input-checkout")
        return checkout / "inputs", _git(checkout, "rev-parse", "HEAD").stdout.strip()
    except Exception:
        logger.exception("Could not fetch the latest editorial inputs.")
        raise HTTPException(503, "Could not fetch the latest drafts from bamba-content. "
                            "Your Studio work is safe. Try Refresh again when the repository is available.") from None


def _cache_dir(kind: str, external_id: str) -> Path:
    key = hashlib.sha256(external_id.encode("utf-8")).hexdigest()
    return settings.content_sync_dir / "input-versions" / kind / key


def _published_cover(kind: str, data: dict[str, Any], name: str) -> Path | None:
    """An input may reuse an existing published cover without duplicating it in Git."""
    if kind == "journeys":
        folder = settings.published_journeys_dir / data["journey"]["id"]
        # IDs are checked against the safe input folder before this is called.
        return folder / name if (folder / name).is_file() else None
    for path in settings.published_guides_dir.glob("*/guided_plan.json"):
        published = json.loads(path.read_text(encoding="utf-8"))
        if (published["guide"]["id"] == data["guide"]["id"]
                and published["poem"]["id"] == data["poem"]["id"]):
            return path.parent / name if (path.parent / name).is_file() else None
    return None


def _stage(kind: str, path: Path) -> Path:
    data = json.loads(path.read_text(encoding="utf-8"))
    key = "guide" if kind == "guides" else "journey"
    # Guide inputs are schemaVersion 2, or 3 for a reader-text poem (no poem words).
    schema = "journey.schema.json"
    if kind == "guides":
        schema = guide_schema_name(data) if data.get("schemaVersion") == 3 else "guided-plan.schema.json"
    errors = validate_json_schema(data, schema)
    if errors:
        raise ValueError(f"the input does not match the schema ({errors[0]}).")
    info = data[key]
    if info["status"] not in {"draft", "in_review"}:
        raise ValueError("input files must be draft or in_review; approval happens in Studio.")
    if kind == "guides":
        if info["poemId"] != data["poem"]["id"]:
            raise ValueError("guide.poemId must match poem.id.")
        groups = [data[field] for field in ("stanzas", "lines", "chunks", "sessions")]
        groups.append([page for session in data["sessions"] for page in session["pages"]])
        if any(len({item["id"] for item in group}) != len(group) for group in groups):
            raise ValueError("stanza, line, chunk, session and page IDs must be unique within their lists.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", path.parent.name):
        raise ValueError("the input folder needs a simple name without spaces or path separators.")
    if kind == "journeys" and info["id"] != path.parent.name:
        raise ValueError("the Journey folder must match its ID.")
    cover = data["poem" if kind == "guides" else "journey"].get("coverImage")
    source_cover = None
    if cover:
        source_cover = path.parent / cover["path"]
        if not source_cover.is_file():
            source_cover = _published_cover(kind, data, cover["path"])
        if source_cover is None:
            raise ValueError(f"cover {cover['path']} is missing; add it beside the input JSON.")
    versions = _cache_dir(kind, info["id"])
    target = versions / str(info["version"])
    saved = target / FILES[kind]
    if saved.is_file():
        comparable = guide_content if kind == "guides" else journey_content
        if comparable(json.loads(saved.read_text())) != comparable(data):
            raise ValueError(f"version {info['version']} already has different input content; use a higher version.")
        if cover and source_cover and (target / cover["path"]).read_bytes() != source_cover.read_bytes():
            raise ValueError(f"version {info['version']} already has different artwork; use a higher version.")
        return saved
    versions.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix=".input-", dir=versions))
    try:
        shutil.copyfile(path, temporary / FILES[kind])
        if cover and source_cover:
            shutil.copyfile(source_cover, temporary / cover["path"])
        temporary.rename(target)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return saved


def _stage_inputs(root: Path, kind: str, report: LoadReport | JourneyLoadReport) -> list[tuple[str, Path]]:
    # Never follow a repository symlink outside its input tree, including folders.
    if not root.is_dir() or root.is_symlink():
        raise HTTPException(409, "The content repository needs a regular inputs folder. Nothing was refreshed.")
    if any(path.is_symlink() for path in root.rglob("*")):
        raise HTTPException(409, "Input folders must contain regular files, without symbolic links. Nothing was refreshed.")
    files = []
    identities: set[str] = set()
    for path in sorted((root / kind).glob(f"*/{FILES[kind]}")):
        try:
            staged = _stage(kind, path)
            info = json.loads(staged.read_text())["guide" if kind == "guides" else "journey"]
            if info["id"] in identities:
                raise ValueError("the same identity appears in more than one input folder.")
            identities.add(info["id"])
            files.append((path.parent.name, staged))
        except (OSError, ValueError, TypeError, KeyError) as error:
            report.fail(path.parent.name, str(error))
    return files


def refresh_guides(db: Session) -> dict[str, Any]:
    with publication_lock:
        root, revision = _input_root()
        if root is None:
            return {**asdict(load_guide_folder(db, settings.guides_dir)), "sourceRevision": None}
        report = LoadReport()
        files = _stage_inputs(root, "guides", report)
        loaded = load_guide_files(db, files)
        for name, path in files:
            if name not in loaded.failed:
                (path.parent / "accepted").touch()
        for name in ("loaded", "skipped", "failed", "problems"):
            getattr(report, name).extend(getattr(loaded, name))
        return {**asdict(report), "sourceRevision": revision}


def refresh_journeys(db: Session) -> dict[str, Any]:
    with publication_lock:
        root, revision = _input_root()
        if root is None:
            report = load_journey_folders(db, [settings.published_journeys_dir, settings.journeys_dir])
            return {**asdict(report), "sourceRevision": None}
        report = JourneyLoadReport()
        # A new Journey may refer to a poem whose first draft arrived in this snapshot.
        guide_report = LoadReport()
        guides = _stage_inputs(root, "guides", guide_report)
        journeys = _stage_inputs(root, "journeys", report)
        loaded = load_guide_files(db, guides)
        for name, path in guides:
            if name not in loaded.failed:
                (path.parent / "accepted").touch()
        report.failed.extend(f"guide: {name}" for name in [*guide_report.failed, *loaded.failed])
        report.problems.extend(f"Guide {problem}" for problem in [*guide_report.problems, *loaded.problems])
        for name, path in journeys:
            load_journey_file(db, path, report, name=name)
            if name not in report.failed:
                (path.parent / "accepted").touch()
        return {**asdict(report), "sourceRevision": revision}


def input_cover(kind: str, external_id: str, version: int, name: str) -> Path | None:
    """Use the latest imported artwork at or before the version being published.

    A Studio text edit advances the authored version but retains its cover. Only
    imported inputs enter this cache; a later unrefreshed Git edit cannot affect it.
    """
    root = _cache_dir(kind, external_id)
    candidates = sorted((path for path in root.iterdir() if path.name.isdigit() and int(path.name) <= version),
                        key=lambda path: int(path.name), reverse=True) if root.is_dir() else []
    for folder in candidates:
        if (folder / "accepted").is_file() and (folder / name).is_file():
            return folder / name
    return None
