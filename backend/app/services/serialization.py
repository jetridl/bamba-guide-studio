from __future__ import annotations

from typing import Any

from sqlalchemy.orm import object_session

from app.models import Guide, GuidePage, GuideReviewComment, GuideSession, Poem, PoemChunk
from app.services.chunk_ordering import chunk_sort_key
from app.services.guide_structure import structure_for_guide
from app.services.page_types import derive_round_type


def page_to_dict(page: GuidePage) -> dict[str, Any]:
    return {
        "id": str(page.id),
        "externalId": page.external_id,
        "type": page.page_type,
        "orderIndex": page.order_index,
        "title": page.title,
        "bodyMarkdown": page.body_markdown,
        "prompt": page.prompt,
        "chunkIds": page.chunk_ids_json or [],
        "roundType": derive_round_type(page.page_type),
        "estimatedSeconds": page.estimated_seconds,
        "metadata": page.metadata_json or {},
    }


def session_to_dict(session: GuideSession) -> dict[str, Any]:
    return {
        "id": str(session.id),
        "externalId": session.external_id,
        "sessionNumber": session.session_number,
        "title": session.title,
        "subtitle": session.subtitle,
        "focusSummary": session.focus_summary,
        "orderIndex": session.order_index,
        "chunkIds": session.chunk_ids_json or [],
        "metadata": session.metadata_json or {},
        "pages": [page_to_dict(page) for page in sorted(session.pages, key=lambda item: item.order_index)],
    }


def chunk_to_dict(chunk: PoemChunk) -> dict[str, Any]:
    return {
        "id": str(chunk.id),
        "externalId": chunk.external_id,
        "sectionId": chunk.section.external_id if chunk.section else None,
        "orderIndex": chunk.order_index,
        "text": chunk.text,
        "metadata": chunk.metadata_json or {},
    }


def poem_to_dict(poem: Poem, structure: dict[str, Any] | None = None) -> dict[str, Any]:
    chunks = sorted(poem.chunks, key=chunk_sort_key)
    if structure is not None:
        by_id = {chunk.external_id: chunk for chunk in chunks}
        chunks = [by_id[item["id"]] for item in sorted(
            structure.get("chunks", []), key=lambda item: item["orderIndex"])
            if item["id"] in by_id]
    return {
        "id": str(poem.id),
        "externalId": poem.external_id,
        "title": poem.title,
        "author": poem.author,
        "text": poem.text,
        "year": poem.year,
        "metadata": poem.metadata_json or {},
        **({"coverImage": poem.cover_image_json} if poem.cover_image_json else {}),
        "chunks": _preview_chunks(poem, chunks, structure),
        **reader_text_to_dict(poem),
    }


def _preview_chunks(poem: Poem, chunks: list[PoemChunk], structure: dict[str, Any] | None) -> list[dict[str, Any]]:
    result = [chunk_to_dict(chunk) for chunk in chunks]
    if structure:
        shapes = {chunk["id"]: chunk for chunk in structure["chunks"]}
        positions = {line["id"]: line["orderIndex"] + 1 for line in structure["lines"]}
        for chunk in result:
            shape = shapes[chunk["externalId"]]
            chunk["lineIds"] = list(shape["lineIds"])
            chunk["lineNumbers"] = [positions[lid] for lid in shape["lineIds"]]
            chunk["label"] = shape.get("label")
    if poem.text_source == "reader" and poem.edition_text and structure:
        from app.services.reader_text.edition import edition_lines

        lines = sorted(structure["lines"], key=lambda line: line["orderIndex"])
        texts = edition_lines(poem.edition_text)
        if len(lines) == len(texts):
            by_line = {line["id"]: text for line, text in zip(lines, texts)}
            by_chunk = {chunk["id"]: chunk for chunk in structure["chunks"]}
            for chunk in result:
                chunk["text"] = "\n".join(by_line[lid] for lid in by_chunk[chunk["externalId"]]["lineIds"])
    return result


def reader_text_to_dict(poem: Poem) -> dict[str, Any]:
    """Text source and edition fields for the guide editor.

    editionText is private: it goes only to the editor of one guide (this
    detail), never into lists, exports, published files or logs.
    """
    reader = poem.text_source == "reader"
    return {
        "textSource": poem.text_source or "bundled",
        "editionName": poem.edition_name,
        "sourceLink": poem.source_link_json,
        "editionText": poem.edition_text if reader else None,
        "hasFingerprint": bool(poem.reader_text_json),
    }


def comment_to_dict(comment: GuideReviewComment) -> dict[str, Any]:
    from app.services.review_notes import note_dict

    return note_dict(comment, comment.review.reviewer)


def attribution(db: Any, item: Any) -> dict[str, Any]:
    """Who worked on the current version of a guide or Journey, with names, and whether that includes you.

    youWorkedOnThis says the signed-in user changed this version or marked it in
    review, so another editor approves it. It is false for an admin, who approves
    their own work.
    """
    from sqlalchemy import select

    from app.core.auth import current_user, default_name, may_approve_own_work
    from app.models.user import User

    contributors = list(getattr(item, "contributors_json", None) or [])
    emails = {email for email in [*contributors, item.submitted_by, item.approved_by, item.published_by] if email}
    names: dict[str, str] = {}
    if db is not None and emails:
        names = {user.email: user.name for user in db.scalars(select(User).where(User.email.in_(emails)))}

    def person(email: str | None) -> dict[str, str] | None:
        return {"email": email, "name": names.get(email) or default_name(email)} if email else None

    user = current_user()
    return {
        "contributors": [person(email) for email in contributors],
        "submittedBy": person(item.submitted_by),
        "approvedBy": person(item.approved_by),
        "publishedBy": person(item.published_by),
        "youWorkedOnThis": bool(
            user
            and not may_approve_own_work(user)
            and (user.email in contributors or user.email == item.submitted_by)
        ),
    }


def guide_to_dict(guide: Guide) -> dict[str, Any]:
    from app.services.guide_versions import is_fixed, next_free_version
    from app.services.publish_service import published_version

    db = object_session(guide)
    comments = [
        comment
        for review in guide.reviews
        for comment in review.comments
    ]
    open_blocking_comments = [
        comment for comment in comments if comment.status == "open" and comment.severity == "blocking"
    ]
    return {
        "id": str(guide.id),
        "externalId": guide.external_id,
        "title": guide.title,
        "description": guide.description,
        "version": guide.version,
        "versionLabel": "latest" if guide.version == 0 else f"v{guide.version}",
        "contentVersion": guide.content_version,
        "publishedVersion": published_version(guide.external_id),
        # The number the next edit moves a fixed version to: above every copy and exports/.
        "nextFreeVersion": next_free_version(db, guide) if db is not None else guide.content_version + 1,
        # Published or saved: the next edit starts version nextFreeVersion.
        "versionFixed": is_fixed(db, guide) if db is not None else guide.version > 0,
        **attribution(db, guide),
        "status": guide.status,
        "metadata": guide.metadata_json or {},
        "poem": poem_to_dict(guide.poem, structure_for_guide(guide)),
        "sessions": [session_to_dict(session) for session in sorted(guide.sessions, key=lambda item: item.order_index)],
        "reviewSummary": {
            "openComments": len([comment for comment in comments if comment.status == "open"]),
            "openBlockingComments": len(open_blocking_comments),
        },
    }


def guide_summary_to_dict(guide: Guide) -> dict[str, Any]:
    return {
        "id": str(guide.id),
        "externalId": guide.external_id,
        "title": guide.title,
        "description": guide.description,
        "version": guide.version,
        "versionLabel": "latest" if guide.version == 0 else f"v{guide.version}",
        "contentVersion": guide.content_version,
        "status": guide.status,
        "poemTitle": guide.poem.title,
        "poemAuthor": guide.poem.author,
        "textSource": guide.poem.text_source or "bundled",
        "sessionCount": len(guide.sessions),
        "updatedAt": guide.updated_at.isoformat() if guide.updated_at else None,
    }


def guide_version_to_dict(guide: Guide) -> dict[str, Any]:
    timestamp = guide.updated_at if guide.version == 0 else guide.created_at
    return {
        "id": str(guide.id),
        "version": guide.version,
        "versionLabel": "latest" if guide.version == 0 else f"v{guide.version}",
        "contentVersion": guide.content_version,
        "status": guide.status,
        "isLatest": guide.version == 0,
        "timestamp": timestamp.isoformat() if timestamp else None,
    }


def guide_group_summary_to_dict(guides: list[Guide], published_version: int | None = None) -> dict[str, Any]:
    saved_versions = sorted([guide.version for guide in guides if guide.version > 0])
    latest = next((guide for guide in guides if guide.version == 0), None)
    if latest is None:
        latest = max(guides, key=lambda guide: guide.version)
    return {
        **guide_summary_to_dict(latest),
        "versionLabel": "latest" if latest.version == 0 else f"v{latest.version}",
        "savedVersions": saved_versions,
        "savedVersionCount": len(saved_versions),
        "latestSavedVersion": saved_versions[-1] if saved_versions else None,
        # The version in exports/, and the highest version Studio holds above it (not published yet).
        "publishedVersion": published_version,
        "newerVersion": _newer_version(guides, published_version),
    }


def _newer_version(guides: list[Guide], published_version: int | None) -> int | None:
    if published_version is None:
        return None
    highest = max(guide.content_version for guide in guides)
    return highest if highest > published_version else None
