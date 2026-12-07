from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.auth import add_contributor, require_publisher
from app.core.config import settings
from app.core.database import get_db
from app.models import Guide, GuidePage, GuideSession, Poem
from app.schemas.api import GuidePatch, PagePatch, ReorderPayload, SessionPatch
from app.services.guide_service import (
    approve_guide,
    duplicate_page,
    ensure_latest_working_copy,
    get_guide_or_404,
    get_page_or_404,
    get_session_or_404,
    guide_label,
    guide_query,
    list_guide_versions,
    mark_edited,
    mark_in_review,
    patch_guide,
    patch_page,
    patch_session,
    reorder_pages,
    reorder_sessions,
    restore_latest_from_version,
    save_guide_version,
)
from app.services.activity import record
from app.services.new_guide import NewGuideInput, build_payload
from app.services.publish_service import published_versions
from app.services.content_inputs import refresh_guides
from app.services.reader_text_service import ReaderTextInput, RenderInput, render_preview, update_reader_text
from app.services.serialization import guide_group_summary_to_dict, guide_to_dict, guide_version_to_dict

router = APIRouter()


@router.get("/guides")
def list_guides(db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    guides = db.scalars(
        select(Guide)
        .options(selectinload(Guide.poem), selectinload(Guide.sessions))
        .order_by(Guide.external_id, Guide.version.desc())
    ).all()
    groups: dict[str, list[Guide]] = {}
    for guide in guides:
        groups.setdefault(guide.external_id, []).append(guide)
    for group in groups.values():
        ensure_latest_working_copy(db, group)
    published = published_versions(settings.published_guides_dir)
    summaries = [guide_group_summary_to_dict(group, published.get(external_id))
                 for external_id, group in groups.items()]
    return sorted(summaries, key=lambda item: item["updatedAt"] or "", reverse=True)


@router.post("/guides/new")
def create_guide(payload: NewGuideInput, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Start a guide from a poem's text. Any editor may; only a publisher imports files."""
    from app.services.import_service import import_guide

    if db.scalar(select(Guide.id).join(Guide.poem).where(
            Poem.title == payload.title.strip(), Poem.author == payload.author.strip())) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail=f"The Studio already has a guide for {payload.title.strip()} "
                                   f"by {payload.author.strip()}.")
    result = import_guide(db, build_payload(db, payload))
    guide = get_guide_or_404(db, uuid.UUID(result["id"]))
    # The person who starts a guide has written it: someone else approves it.
    add_contributor(guide)
    db.commit()
    record(db, "created", "guide", guide.id, guide_label(guide))
    return guide_to_dict(guide)


@router.post("/guides/refresh", dependencies=[Depends(require_publisher)])
def refresh_guide_sources(db: Session = Depends(get_db)) -> dict[str, Any]:
    """Fetch repository drafts and load their versions, preserving Studio work."""
    result = refresh_guides(db)
    record(db, "refreshed", "guides", None, "Guide inputs",
           {"loaded": result["loaded"], "failed": result["failed"], "sourceRevision": result["sourceRevision"]})
    return result


@router.get("/guides/{guide_id}")
def get_guide(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    return guide_to_dict(get_guide_or_404(db, guide_id))


@router.get("/guides/{guide_id}/versions")
def get_guide_versions(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> list[dict[str, Any]]:
    return [guide_version_to_dict(guide) for guide in list_guide_versions(db, get_guide_or_404(db, guide_id))]


@router.patch("/guides/{guide_id}")
def update_guide(guide_id: uuid.UUID, payload: GuidePatch, db: Session = Depends(get_db)) -> dict[str, Any]:
    return patch_guide(db, get_guide_or_404(db, guide_id), payload)


@router.put("/guides/{guide_id}/reader-text")
def put_reader_text(guide_id: uuid.UUID, payload: ReaderTextInput, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Text source, edition name, private edition text and source link of the guide's poem."""
    return update_reader_text(db, get_guide_or_404(db, guide_id), payload)


@router.post("/guides/{guide_id}/render-placeholders")
def render_placeholders(guide_id: uuid.UUID, payload: RenderInput, db: Session = Depends(get_db)) -> dict[str, Any]:
    """Placeholders filled from the poem, for the editor's preview only. Nothing is stored."""
    return {"texts": render_preview(get_guide_or_404(db, guide_id), payload.texts)}


@router.delete("/guides/{guide_id}", status_code=status.HTTP_204_NO_CONTENT,
               dependencies=[Depends(require_publisher)])
def delete_guide(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    guide = get_guide_or_404(db, guide_id)
    label = guide_label(guide)
    db.delete(guide)
    db.commit()
    record(db, "deleted", "guide", guide_id, label)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/guides/{guide_id}/mark-in-review")
def mark_guide_in_review(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    return mark_in_review(db, get_guide_or_404(db, guide_id))


@router.post("/guides/{guide_id}/approve")
def approve(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    return approve_guide(db, get_guide_or_404(db, guide_id))


@router.post("/guides/{guide_id}/save-version")
def save_version(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    result = save_guide_version(db, get_guide_or_404(db, guide_id))
    record(db, "saved_version", "guide", guide_id, result["poem"]["title"], {"version": result["contentVersion"]})
    return result


@router.post("/guides/{guide_id}/restore-latest", dependencies=[Depends(require_publisher)])
def restore_latest(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    source = get_guide_or_404(db, guide_id)
    from_version = source.version
    result = restore_latest_from_version(db, source)
    record(db, "restored_version", "guide", result["id"], result["poem"]["title"],
           {"from": from_version, "version": result["contentVersion"]})
    return result


@router.post("/guides/{guide_id}/sessions")
def create_session(guide_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    guide = db.scalar(guide_query().where(Guide.id == guide_id))
    if guide is None:
        return get_guide_or_404(db, guide_id)
    if guide.version > 0:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Saved versions are read-only. Restore this version to latest before editing.",
        )
    order_index = max((session.order_index for session in guide.sessions), default=-1) + 1
    session = GuideSession(
        guide=guide,
        external_id=f"{guide.external_id}_session_{order_index + 1}",
        session_number=order_index + 1,
        title="Untitled session",
        order_index=order_index,
        chunk_ids_json=[],
        metadata_json={},
    )
    db.add(session)
    mark_edited(guide)
    db.commit()
    db.refresh(session)
    return {"id": str(session.id), "externalId": session.external_id}


@router.patch("/sessions/{session_id}")
def update_session(session_id: uuid.UUID, payload: SessionPatch, db: Session = Depends(get_db)) -> dict[str, Any]:
    return patch_session(db, get_session_or_404(db, session_id), payload)


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    session = get_session_or_404(db, session_id)
    mark_edited(session.guide)
    db.delete(session)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/guides/{guide_id}/sessions/reorder")
def reorder_guide_sessions(guide_id: uuid.UUID, payload: ReorderPayload, db: Session = Depends(get_db)) -> dict[str, Any]:
    return reorder_sessions(db, get_guide_or_404(db, guide_id), payload)


@router.post("/sessions/{session_id}/pages")
def create_page(session_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    session = db.scalar(
        select(GuideSession)
        .options(selectinload(GuideSession.pages), selectinload(GuideSession.guide))
        .where(GuideSession.id == session_id)
    )
    if session is None:
        session = get_session_or_404(db, session_id)
    order_index = max((page.order_index for page in session.pages), default=-1) + 1
    page = GuidePage(
        session=session,
        external_id=f"{session.external_id}_page_{order_index + 1}",
        page_type="commentary",
        order_index=order_index,
        title="Untitled page",
        body_markdown="",
        chunk_ids_json=[],
        metadata_json={},
    )
    db.add(page)
    mark_edited(session.guide)
    db.commit()
    db.refresh(page)
    return {"id": str(page.id), "externalId": page.external_id}


@router.patch("/pages/{page_id}")
def update_page(page_id: uuid.UUID, payload: PagePatch, db: Session = Depends(get_db)) -> dict[str, Any]:
    return patch_page(db, get_page_or_404(db, page_id), payload)


@router.delete("/pages/{page_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_page(page_id: uuid.UUID, db: Session = Depends(get_db)) -> Response:
    page = get_page_or_404(db, page_id)
    mark_edited(page.session.guide)
    db.delete(page)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/sessions/{session_id}/pages/reorder")
def reorder_session_pages(session_id: uuid.UUID, payload: ReorderPayload, db: Session = Depends(get_db)) -> dict[str, Any]:
    return reorder_pages(db, get_session_or_404(db, session_id), payload)


@router.post("/pages/{page_id}/duplicate")
def duplicate_guide_page(page_id: uuid.UUID, db: Session = Depends(get_db)) -> dict[str, Any]:
    return duplicate_page(db, get_page_or_404(db, page_id))
