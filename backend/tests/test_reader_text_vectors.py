"""The vendored bamba-words module reproduces the shared vectors exactly (bamba make_vectors.py --check)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.reader_text.bamba_words import (  # noqa: E402
    ALGORITHM,
    GuideShape,
    LineSpec,
    build_reader_text,
    match_reader_text,
    words_of,
)

VECTORS = json.loads((Path(__file__).parent / "fixtures/reader_text/vectors.json").read_text(encoding="utf-8"))
GUIDES = {guide["poemId"]: guide for guide in VECTORS["guides"]}


def test_vectors_use_this_algorithm() -> None:
    assert VECTORS["algorithm"] == ALGORITHM


@pytest.mark.parametrize("vector", VECTORS["normalise"], ids=lambda vector: vector["text"][:30] or "empty")
def test_normalise(vector: dict) -> None:
    assert words_of(vector["text"]) == vector["words"]


@pytest.mark.parametrize("vector", VECTORS["guides"], ids=lambda vector: vector["poemId"])
def test_guides(vector: dict) -> None:
    specs = [LineSpec(line["id"], line["text"]) for line in vector["lines"]]
    built = build_reader_text(vector["poemId"], specs)
    plan = {
        "poem": {"id": vector["poemId"], "readerText": built["readerText"]},
        "lines": [{"id": spec.id, "orderIndex": index, **built["lines"][spec.id]} for index, spec in enumerate(specs)],
    }
    assert plan == vector["expected"]


def test_matches() -> None:
    assert VECTORS["matches"]
    for vector in VECTORS["matches"]:
        result = match_reader_text(vector["text"], GuideShape.from_guide(GUIDES[vector["poemId"]]["expected"]))
        actual = {
            "status": result.status,
            "method": result.method,
            "lines": result.lines,
            "issues": [{"kind": i.kind, "lines": i.lines, "start": i.start, "end": i.end} for i in result.issues],
            "ignoredLines": result.ignored_lines,
        }
        assert actual == vector["expected"], f"{vector['poemId']}: {vector['input']}"


def test_vendored_module_matches_its_source_when_available() -> None:
    """Byte-identical to bamba's tool/reader_text/bamba_words.py except the header and the fold-table path."""
    source = ROOT.parent / "bamba/tool/reader_text/bamba_words.py"
    if not source.is_file():
        pytest.skip("the bamba repository is not checked out beside the Studio")
    vendored = (ROOT / "backend/app/services/reader_text/bamba_words.py").read_text(encoding="utf-8")
    header = vendored.index('"""')  # the comment block above the module docstring
    body = vendored[header:]
    original = source.read_text(encoding="utf-8")
    differing = [(a, b) for a, b in zip(body.splitlines(), original.splitlines()) if a != b]
    assert len(body.splitlines()) == len(original.splitlines())
    assert [a for a, _ in differing] == [
        '_FOLD_PATH = Path(__file__).resolve().parent / "fold_table.json"  # Studio: vendored beside this file'
    ]
