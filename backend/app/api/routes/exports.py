from __future__ import annotations

import json
import uuid
from typing import Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.core.auth import current_email, require_publisher
from app.core.config import settings
from app.core.database import get_db
from app.services.export_service import export_guide
from app.services.activity import record
from app.services.guide_service import get_guide_or_404, guide_label
from app.services.publish_service import publish_guide
from app.services.content_repository import publication_lock, sync_content, sync_status

router = APIRouter()


@router.post("/guides/{guide_id}/publish", dependencies=[Depends(require_publisher)])
def publish_guide_json(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    guide = get_guide_or_404(db, guide_id)
    with publication_lock:
        result = publish_guide(db, guide, settings.published_guides_dir, settings.guides_dir)
        guide.published_by = current_email()
        record(db, "published", "guide", guide.id, guide_label(guide),
               {"version": guide.content_version, "path": result["path"]})
        result["sync"] = sync_content()
        return result


@router.get("/content-sync")
def content_sync_status() -> dict[str, Any]:
    return sync_status()


@router.get("/guides/{guide_id}/export", dependencies=[Depends(require_publisher)])
def export_guide_json(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    guide = get_guide_or_404(db, guide_id)
    payload = export_guide(db, guide)
    record(db, "downloaded", "guide", guide.id, guide_label(guide), {"version": guide.content_version})
    filename = f"{payload['poem']['id']}_guided_plan.json"
    return Response(
        content=json.dumps(payload, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
