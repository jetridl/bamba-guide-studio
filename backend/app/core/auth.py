"""Who is signed in, and what they may do.

Cloudflare Access decides who reaches the Studio at all: it puts a signed token
(Cf-Access-Jwt-Assertion) on every request. The backend checks that token
against the team's public keys and the Access application's AUD tag, and never
trusts a plain email header. The Studio's own users table then gives each
person a role:

    editor     edit, create guides and Journeys in the app, write and close notes,
               mark in review, approve other people's work
    publisher  everything an editor does, plus publish, download, import files,
               Refresh from disk, and use an older version as the latest
    admin      everything a publisher does, plus manage users, and approve
               their own work, so one admin can run the whole chain alone

Someone who passes Access but has no role yet waits for an admin. Emails in
STUDIO_ADMIN_EMAILS are always admins, so the Studio can never lock them out.
"""

from __future__ import annotations

import logging
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.database import get_db
from app.models.user import ROLES, User

logger = logging.getLogger(__name__)

DEV_USER_HEADER = "X-Studio-Dev-User"
ACCESS_HEADER = "Cf-Access-Jwt-Assertion"
ACCESS_COOKIE = "CF_Authorization"
# last_seen_at is written at most this often, not on every request.
SEEN_INTERVAL = timedelta(minutes=5)


@dataclass(frozen=True)
class CurrentUser:
    email: str
    name: str
    role: str | None
    active: bool

    def has_role(self, minimum: str) -> bool:
        return self.active and self.role in ROLES and ROLES.index(self.role) >= ROLES.index(minimum)


# The signed-in user for this request. Services read it to attribute work and
# log activity; it is None for startup loading and the content sync worker.
_current_user: ContextVar[CurrentUser | None] = ContextVar("current_user", default=None)


def current_user() -> CurrentUser | None:
    return _current_user.get()


def default_name(email: str) -> str:
    """"ana.silva@example.com" -> "Ana Silva", until an admin sets a name."""
    local = email.split("@", 1)[0]
    words = [word for word in local.replace(".", " ").replace("_", " ").replace("-", " ").split() if word]
    return " ".join(word.capitalize() for word in words) or email


def check_auth_settings() -> None:
    """Refuse to start without a way to check sign-ins. Called at startup."""
    if settings.auth_mode == "dev":
        logger.warning("AUTH_MODE=dev: sign-in is not checked. Never use this on the server.")
        return
    if settings.auth_mode != "cloudflare":
        raise RuntimeError(f"AUTH_MODE must be 'cloudflare' or 'dev', not {settings.auth_mode!r}.")
    if not settings.cf_access_team_domain or not settings.cf_access_aud:
        raise RuntimeError(
            "Set CF_ACCESS_TEAM_DOMAIN and CF_ACCESS_AUD (Cloudflare Zero Trust > Access > Applications), "
            "or AUTH_MODE=dev on a laptop."
        )


def _issuer() -> str:
    domain = settings.cf_access_team_domain.strip().removeprefix("https://").rstrip("/")
    return f"https://{domain}"


@lru_cache(maxsize=1)
def _keys(issuer: str) -> jwt.PyJWKClient:
    # Caches the team's public keys, and fetches again when Cloudflare rotates them.
    return jwt.PyJWKClient(f"{issuer}/cdn-cgi/access/certs", cache_keys=True, lifespan=3600)


def verify_access_token(token: str) -> str:
    """The email in a valid Cloudflare Access token. Raises 401 for anything else."""
    issuer = _issuer()
    try:
        key = _keys(issuer).get_signing_key_from_jwt(token)
        claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=settings.cf_access_aud, issuer=issuer)
    except (jwt.PyJWTError, jwt.PyJWKClientError) as error:
        logger.warning("Rejected a Cloudflare Access token: %s", error)
        raise _signed_out() from error
    email = claims.get("email")
    if not isinstance(email, str) or "@" not in email:
        # A service token has no email: it is not a person and gets no role.
        raise _signed_out()
    return email.strip().lower()


def _signed_out() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "signed_out", "message": "Sign in again: reload the page to go through Cloudflare Access."},
    )


def _email_from_request(request: Request) -> tuple[str, bool]:
    """The signed-in email, and whether it is the dev mode's own admin."""
    if settings.auth_mode == "dev":
        named = request.headers.get(DEV_USER_HEADER, "").strip().lower()
        return (named, False) if named else (settings.dev_user_email.lower(), True)
    token = request.headers.get(ACCESS_HEADER) or request.cookies.get(ACCESS_COOKIE)
    if not token:
        raise _signed_out()
    return verify_access_token(token), False


def _load_user(db: Session, email: str, dev_admin: bool) -> CurrentUser:
    user = db.scalar(select(User).where(User.email == email))
    always_admin = email in settings.admin_emails or dev_admin
    now = datetime.now(UTC)
    if user is None:
        # First visit through Access: wait for an admin, unless always an admin.
        # In dev mode, a named user starts as an editor so the tests can act as one.
        role = "admin" if always_admin else ("editor" if settings.auth_mode == "dev" else None)
        user = User(email=email, name=default_name(email), role=role, active=True, last_seen_at=now)
        db.add(user)
        db.commit()
    else:
        changed = False
        if always_admin and (user.role != "admin" or not user.active):
            user.role, user.active, changed = "admin", True, True
        seen = user.last_seen_at
        if seen is not None and seen.tzinfo is None:
            seen = seen.replace(tzinfo=UTC)
        if seen is None or now - seen > SEEN_INTERVAL:
            user.last_seen_at, changed = now, True
        if changed:
            db.commit()
    return CurrentUser(email=user.email, name=user.name, role=user.role, active=user.active)


async def identify(request: Request, db: Session = Depends(get_db)) -> CurrentUser:
    """Who is signed in, whether or not they have a role yet. Sets the request's current user."""
    # Blocking work (fetching Cloudflare's keys, the database) runs off the event loop;
    # the current user is set here, so the endpoint sees it.
    email, dev_admin = await run_in_threadpool(_email_from_request, request)
    user = await run_in_threadpool(_load_user, db, email, dev_admin)
    _current_user.set(user)
    return user


def _forbidden(code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail={"code": code, "message": message})


async def require_member(user: CurrentUser = Depends(identify)) -> CurrentUser:
    """Any active user with a role."""
    if not user.active:
        raise _forbidden("inactive", f"{user.email} no longer has access to the Studio.")
    if user.role is None:
        raise _forbidden("no_role", f"You are signed in as {user.email}, but have no role in the Studio yet. "
                                    "Ask the admin to add you.")
    return user


async def require_publisher(user: CurrentUser = Depends(require_member)) -> CurrentUser:
    if not user.has_role("publisher"):
        raise _forbidden("needs_publisher", "Only a publisher can do this.")
    return user


async def require_admin(user: CurrentUser = Depends(require_member)) -> CurrentUser:
    if not user.has_role("admin"):
        raise _forbidden("needs_admin", "Only an admin can do this.")
    return user


def may_approve_own_work(user: CurrentUser | None) -> bool:
    """Admins are outside the two-person rule.

    A Studio with one person still has to work: an admin writes, marks in
    review, approves and publishes alone. Editors and publishers keep the rule.
    """
    return bool(user and user.has_role("admin"))


def check_second_editor(contributors: list[str] | None, submitted_by: str | None, noun: str) -> None:
    """The two-person rule: whoever changed a version or marked it in review does not approve it."""
    user = current_user()
    if user is None or may_approve_own_work(user):
        return
    if user.email == submitted_by or user.email in (contributors or []):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"You worked on this version of the {noun}, so another editor approves it.",
        )


def add_contributor(target: object) -> None:
    """Record the signed-in user as having changed the current version of a guide or Journey."""
    user = current_user()
    if user is None:
        return
    contributors = list(getattr(target, "contributors_json", None) or [])
    if user.email not in contributors:
        target.contributors_json = [*contributors, user.email]  # type: ignore[attr-defined]


def start_attribution(target: object, *, with_current_user: bool = True) -> None:
    """A new version starts: only the person starting it has worked on it, and nobody has approved it."""
    user = current_user()
    target.contributors_json = [user.email] if user and with_current_user else []  # type: ignore[attr-defined]
    target.submitted_by = None  # type: ignore[attr-defined]
    target.approved_by = None  # type: ignore[attr-defined]


def current_email() -> str | None:
    user = current_user()
    return user.email if user else None
