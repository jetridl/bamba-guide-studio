from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.auth import require_publisher
from app.core.database import get_db
from app.services.activity import record
from app.services.import_service import import_guide
from app.services.review_service import import_review

router = APIRouter()


# Only a publisher brings in files. Everyone else creates guides in the Studio.
@router.post("/import/guide", dependencies=[Depends(require_publisher)])
def import_guide_json(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    result = import_guide(db, payload)
    record(db, "imported", "guide", result["id"], result["poem"]["title"], {"version": result["contentVersion"]})
    return result


@router.post("/import/review", dependencies=[Depends(require_publisher)])
def import_review_json(payload: dict[str, Any], db: Session = Depends(get_db)) -> dict[str, Any]:
    result = import_review(db, payload)
    record(db, "imported_review", "guide", result["guideId"], payload.get("guideId", ""),
           {"reviewer": payload.get("reviewer"), "notes": len(result["comments"])})
    return result
