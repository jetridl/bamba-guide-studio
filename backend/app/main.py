import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.api.routes import exports, guides, imports, journeys, people, reviews, validation
from app.core.auth import check_auth_settings, require_member
from app.core.config import settings
from app.core.database import SessionLocal, get_db
from app.services.journey_loader import load_journey_folders
from app.services.published_guides import load_published_guides
from app.services.content_repository import content_sync_worker

logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(name)s - %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    # No way to check sign-ins: refuse to start rather than run open.
    check_auth_settings()
    if settings.load_published_guides:
        try:
            with SessionLocal() as db:
                load_published_guides(db, settings.published_guides_dir)
                # After the guides: a Journey needs its poems in Studio.
                load_journey_folders(db, [settings.published_journeys_dir])
        except Exception:
            # A loading problem must not stop the Studio from starting.
            logger.exception("Could not load published guides.")
    worker = asyncio.create_task(content_sync_worker()) if settings.content_sync_enabled else None
    try:
        yield
    finally:
        if worker is not None:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


app = FastAPI(title="Bamba Guide Studio API", lifespan=lifespan)

@app.middleware("http")
async def refuse_cross_site_changes(request: Request, call_next):  # type: ignore[no-untyped-def]
    """Browsers send the Cloudflare sign-in cookie with every request, even one another site starts.

    So a change (anything but GET, HEAD or OPTIONS) that the browser marks as
    cross-site is refused: only the Studio's own pages may change content.
    """
    if request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse(status_code=403, content={"detail": {
            "code": "cross_site", "message": "Changes must come from the Studio itself."}})
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Every content route needs a signed-in user with a role; some need more (see app/core/auth.py).
# /api/health stays open for the container health check, and /api/me answers before a role is given.
member = [Depends(require_member)]
app.include_router(people.router, prefix="/api", tags=["people"])
app.include_router(journeys.router, prefix="/api", tags=["journeys"], dependencies=member)
app.include_router(guides.router, prefix="/api", tags=["guides"], dependencies=member)
app.include_router(imports.router, prefix="/api", tags=["imports"], dependencies=member)
app.include_router(exports.router, prefix="/api", tags=["exports"], dependencies=member)
app.include_router(validation.router, prefix="/api", tags=["validation"], dependencies=member)
app.include_router(reviews.router, prefix="/api", tags=["reviews"], dependencies=member)


@app.get("/api/health")
def health(db: Session = Depends(get_db)) -> dict[str, str]:
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        raise HTTPException(status_code=503, detail="Database unavailable") from None
    return {"status": "ok"}
