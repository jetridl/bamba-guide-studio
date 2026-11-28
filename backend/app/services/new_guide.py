"""Start a guide in the Studio, from a poem's title, author and text.

Editors create guides here; only a publisher imports JSON files. The Studio
splits the text into stanzas (separated by a blank line) and lines, makes one
chunk per stanza, and starts one session with the whole poem, so the editor has
something to shape. Everything after that is ordinary editing.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

from fastapi import HTTPException, status
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Guide, Poem
from app.schemas.api import CamelModel


class NewGuideInput(CamelModel):
    title: str = Field(min_length=1)
    author: str = Field(min_length=1)
    year: int | None = None
    text: str = Field(min_length=1)


def _slug(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "_", ascii_text.lower()).strip("_")


def _stanzas(text: str) -> list[list[str]]:
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip())
    stanzas = [[line.rstrip() for line in block.split("\n") if line.strip()] for block in blocks]
    return [stanza for stanza in stanzas if stanza]


def _free_poem_id(db: Session, base: str) -> str:
    """A poem ID nobody uses yet, as a guide ID based on it: the IDs never change once saved."""
    candidate, number = base, 1
    while db.scalar(select(Poem.id).where(Poem.external_id == candidate)) is not None or db.scalar(
        select(Guide.id).where(Guide.external_id == f"{candidate}_guide")
    ) is not None:
        number += 1
        candidate = f"{base}_{number}"
    return candidate


def build_payload(db: Session, data: NewGuideInput) -> dict[str, Any]:
    title, author = data.title.strip(), data.author.strip()
    stanzas = _stanzas(data.text)
    if not stanzas:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Paste the poem's text.")
    base = _slug(title)
    if not base:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail="Give the poem a title with letters or numbers.")
    poem_id = _free_poem_id(db, base)
    text = "\n\n".join("\n".join(stanza) for stanza in stanzas)

    stanza_rows, line_rows, chunk_rows = [], [], []
    for stanza_index, stanza in enumerate(stanzas):
        stanza_id = f"stanza_{stanza_index + 1}"
        stanza_rows.append({"id": stanza_id, "orderIndex": stanza_index, "metadata": {}})
        line_ids = []
        for line_index, line in enumerate(stanza):
            line_id = f"{stanza_id}_line_{line_index + 1}"
            line_ids.append(line_id)
            line_rows.append({"id": line_id, "stanzaId": stanza_id, "orderIndex": len(line_rows),
                              "stanzaOrderIndex": line_index, "text": line, "metadata": {}})
        chunk_rows.append({"id": f"chunk_{stanza_index + 1}", "orderIndex": stanza_index, "lineIds": line_ids,
                           "label": f"Stanza {stanza_index + 1}", "metadata": {}})

    return {
        "schemaVersion": 2,
        "guide": {
            "id": f"{poem_id}_guide",
            "poemId": poem_id,
            "title": f"{title} Guided Plan",
            "version": 1,
            "status": "draft",
            "description": f"A guided plan for {author}'s {title}.",
            "metadata": {},
        },
        "poem": {"id": poem_id, "title": title, "author": author, "text": text, "year": data.year, "metadata": {}},
        "stanzas": stanza_rows,
        "lines": line_rows,
        "chunks": chunk_rows,
        "sessions": [{
            "id": f"{poem_id}_day_1",
            "sessionNumber": 1,
            "title": "Day 1",
            "orderIndex": 0,
            "chunkIds": [chunk_rows[0]["id"]],
            "metadata": {},
            "pages": [{
                "id": "day1_page1_whole_poem",
                "type": "poem_chunk",
                "title": "The Whole Poem",
                "orderIndex": 0,
                "bodyMarkdown": text,
                "chunkIds": [],
                "metadata": {"scope": "whole_poem", "source": "poem_text"},
            }],
        }],
    }
