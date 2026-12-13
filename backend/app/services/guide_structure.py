from __future__ import annotations

from typing import Any

from app.models import Guide


def structure_for_guide(guide: Guide) -> dict[str, Any] | None:
    """Keep retired chunk shapes available to the guide versions using them.

    Poem rows are shared across history. A new structural revision can add
    chunks without deleting old rows or changing the earlier saved plan.
    """
    current = guide.poem.structure_json
    referenced = {cid for session in guide.sessions
                  for cid in (session.chunk_ids_json or [])}
    referenced.update(cid for session in guide.sessions for page in session.pages
                      for cid in (page.chunk_ids_json or []))
    if current and referenced <= {chunk["id"] for chunk in current.get("chunks", [])}:
        return current
    snapshot = guide.import_snapshot_json or {}
    if all(key in snapshot for key in ("stanzas", "lines", "chunks")):
        if referenced <= {chunk["id"] for chunk in snapshot["chunks"]}:
            return {key: snapshot[key] for key in ("stanzas", "lines", "chunks")}
    return current
