"""The Studio side of reader-text guides: the private edition text and what is built from it.

The edition text is the editor's copy of the poem as students hold it. It lives
only in the poems.edition_text column. Nothing here writes it to a file, a log
or an export: it is read to build the fingerprint, to check for quotations and
to render the editor's preview.

Edition format (the same as bamba's tool/reader_text/reader_guide.py): one poem
line per line, a blank line between stanzas, and an optional stanza title on
its own line starting with "## ".
"""

from __future__ import annotations

import re
from typing import Any

from app.services.reader_text.bamba_words import (
    PLACEHOLDER_PARTS,
    LineSpec,
    ReaderTextError,
    build_reader_text,
    render_placeholders,
    validate_reader_text_guide,
)

# The app opens a source link only on these hosts (bamba lib/core/links/approved_sources.dart).
ALLOWED_HOSTS = frozenset({
    "www.poetryfoundation.org", "poetryfoundation.org",
    "allpoetry.com", "www.poemhunter.com",
    "www.poetryinternational.com", "www.scottishpoetrylibrary.org.uk",
    "www.aflitrica.co.za", "a.kwikweb.co.za",
    "www.englishexperience.co.za", "duxburytutors.co.za", "www.eisteddfod.co.za",
})
FINGERPRINT_KEYS = ("algorithm", "wordCount", "sha256", "hints")

__all__ = [
    "ALLOWED_HOSTS",
    "ReaderTextError",
    "build_shape",
    "edition_lines",
    "fingerprint",
    "read_edition",
    "reader_text_issues",
    "render_texts",
    "source_link_problem",
]


def read_edition(text: str) -> list[dict[str, Any]]:
    """Stanzas of {"title": str | None, "lines": [str]}."""
    stanzas: list[dict[str, Any]] = []
    current: dict[str, Any] | None = None
    for raw in (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw.rstrip()
        if not line.strip():
            current = None
            continue
        if line.startswith("## "):
            current = {"title": line[3:].strip(), "lines": []}
            stanzas.append(current)
            continue
        if current is None:
            current = {"title": None, "lines": []}
            stanzas.append(current)
        current["lines"].append(line)
    return [stanza for stanza in stanzas if stanza["lines"]]


def edition_lines(text: str | None) -> list[str]:
    return [line for stanza in read_edition(text or "") for line in stanza["lines"]]


def fingerprint(reader_text: dict[str, Any] | None) -> dict[str, Any]:
    """The part of readerText the edition determines."""
    reader_text = reader_text or {}
    return {key: reader_text.get(key) for key in FINGERPRINT_KEYS}


def build_shape(poem_id: str, line_ids: list[str], text: str) -> dict[str, Any]:
    """{"readerText": fingerprint, "lines": {lineId: {wordCount, edgeNumbers?}}} for the edition.

    Raises ReaderTextError when the edition cannot describe the guide's lines.
    """
    lines = edition_lines(text)
    if len(lines) != len(line_ids):
        raise ReaderTextError(
            f"The edition has {len(lines)} lines and the guide has {len(line_ids)}. "
            "Put one poem line on each line, with a blank line between stanzas."
        )
    return build_reader_text(poem_id, [LineSpec(line_id, line) for line_id, line in zip(line_ids, lines)])


_LINK = re.compile(r"^https://([^/]+)/")


def source_link_problem(link: dict[str, Any] | None) -> str | None:
    """Why a source link cannot ship, or None when it may."""
    if not link:
        return None
    host = _LINK.match(str(link.get("url") or ""))
    if not host or host.group(1).lower() not in ALLOWED_HOSTS:
        return "The source link must be an https address on " + " or ".join(sorted(ALLOWED_HOSTS)) + "."
    if not str(link.get("label") or "").strip():
        return "Give the source link a label, such as Poetry Foundation."
    return None


def reader_text_issues(plan: dict[str, Any], text: str) -> list[dict[str, Any]]:
    """Every blocking check of the reader-text guide, in the vendored module's issue shape."""
    return validate_reader_text_guide(plan, edition_lines(text), allowed_hosts=set(ALLOWED_HOSTS))


def render_texts(texts: list[str | None], line_ids: list[str], display_lines: list[str],
                 stanza_breaks_after: set[int]) -> list[str | None]:
    """Fill placeholders for the preview. A placeholder that cannot render stays as written."""

    def render(text: str | None) -> str | None:
        if not text or "{{" not in text:
            return text

        def one(match: re.Match[str]) -> str:
            try:
                return render_placeholders(match.group(0), line_ids, display_lines, stanza_breaks_after)
            except (KeyError, IndexError, ValueError):
                return match.group(0)

        return PLACEHOLDER_PARTS.sub(one, text)

    return [render(text) for text in texts]
