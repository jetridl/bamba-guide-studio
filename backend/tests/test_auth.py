# ruff: noqa: F811
from __future__ import annotations

import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from test_guides import APPROVER, WRITER, approve, client, load_example  # noqa: F401

from app.core import auth
from app.core.config import settings
from app.core.database import get_db
from app.main import app
from app.models.user import User
from app.services.json_schema import validate_json_schema

EDITOR = {"X-Studio-Dev-User": "editor@test"}
POEM = {"title": "A Small Poem", "author": "Ann Example", "year": 1901,
        "text": "First line here,\nsecond line there.\n\nA second stanza\nends the poem."}


def as_user(email: str) -> dict[str, str]:
    return {"X-Studio-Dev-User": email}


def set_role(email: str, role: str | None, active: bool = True) -> None:
    db = next(app.dependency_overrides[get_db]())
    user = db.query(User).filter(User.email == email).one_or_none()
    if user is None:
        user = User(email=email, name=email.split("@")[0], role=role, active=active)
        db.add(user)
    user.role, user.active = role, active
    db.commit()
    db.close()


# Roles


def test_me_names_the_signed_in_user(client: TestClient) -> None:
    me = client.get("/api/me").json()
    assert (me["email"], me["role"], me["authMode"]) == ("admin@localhost", "admin", "dev")
    assert client.get("/api/me", headers=as_user("ana.silva@test")).json()["name"] == "Ana Silva"


def test_editors_cannot_publish_import_or_refresh(client: TestClient) -> None:
    guide = client.post("/api/guides/new", json=POEM, headers=EDITOR).json()
    guide_id = guide["id"]
    for method, url, body in [
        ("post", f"/api/guides/{guide_id}/publish", None),
        ("get", f"/api/guides/{guide_id}/export", None),
        ("post", "/api/import/guide", load_example()),
        ("post", "/api/import/review", {}),
        ("post", "/api/guides/refresh", None),
        ("post", "/api/journeys/refresh", None),
        ("post", f"/api/guides/{guide_id}/restore-latest", None),
        ("delete", f"/api/guides/{guide_id}", None),
        ("get", "/api/users", None),
    ]:
        response = client.request(method, url, json=body, headers=EDITOR)
        assert response.status_code == 403, (url, response.text)
    # Editors still edit and create.
    assert client.patch(f"/api/guides/{guide_id}", json={"description": "Mine"}, headers=EDITOR).status_code == 200


def test_publishers_publish_but_do_not_manage_users(client: TestClient) -> None:
    set_role("pub@test", "publisher")
    assert client.post("/api/import/guide", json=load_example(), headers=as_user("pub@test")).status_code == 200
    assert client.get("/api/users", headers=as_user("pub@test")).status_code == 403


def test_waiting_and_switched_off_users_see_nothing(client: TestClient) -> None:
    set_role("new@test", None)
    set_role("gone@test", "editor", active=False)

    waiting = client.get("/api/guides", headers=as_user("new@test"))
    gone = client.get("/api/guides", headers=as_user("gone@test"))

    assert waiting.status_code == 403 and waiting.json()["detail"]["code"] == "no_role"
    assert gone.status_code == 403 and gone.json()["detail"]["code"] == "inactive"
    # They can still see who they are signed in as.
    assert client.get("/api/me", headers=as_user("new@test")).json()["role"] is None
    assert client.get("/api/health").status_code == 200


# The two-person rule


def test_the_writer_cannot_approve_their_own_guide(client: TestClient) -> None:
    guide = client.post("/api/guides/new", json=POEM, headers=WRITER).json()
    url = f"/api/guides/{guide['id']}"
    assert client.post(f"{url}/mark-in-review", headers=WRITER).status_code == 200

    own = client.post(f"{url}/approve", headers=WRITER)

    assert own.status_code == 409 and "another editor approves it" in own.json()["detail"]
    assert client.get(url, headers=WRITER).json()["youWorkedOnThis"] is True
    assert client.get(url, headers=APPROVER).json()["youWorkedOnThis"] is False
    approved = client.post(f"{url}/approve", headers=APPROVER).json()
    assert (approved["status"], approved["approvedBy"]["email"], approved["submittedBy"]["email"]) == (
        "approved", "approver@test", "writer@test")


def test_anyone_who_edited_the_version_cannot_approve_it(client: TestClient) -> None:
    guide = client.post("/api/guides/new", json=POEM, headers=WRITER).json()
    url = f"/api/guides/{guide['id']}"
    page = guide["sessions"][0]["pages"][0]
    client.patch(f"/api/pages/{page['id']}", json={"title": "A tweak"}, headers=EDITOR)
    client.post(f"{url}/mark-in-review", headers=WRITER)

    assert client.post(f"{url}/approve", headers=EDITOR).status_code == 409
    contributors = [person["email"] for person in client.get(url).json()["contributors"]]
    assert contributors == ["writer@test", "editor@test"]
    assert client.post(f"{url}/approve", headers=APPROVER).status_code == 200


def test_a_new_version_starts_with_only_its_editor(client: TestClient, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "published_guides_dir", tmp_path / "exports")
    monkeypatch.setattr(settings, "guides_dir", tmp_path / "guides")
    guide = client.post("/api/guides/new", json=POEM, headers=WRITER).json()
    url = f"/api/guides/{guide['id']}"
    assert approve(client, f"{url}/approve").status_code == 200
    assert client.post(f"{url}/publish").status_code == 200
    assert client.get(url).json()["publishedBy"]["email"] == "admin@localhost"

    edited = client.patch(url, json={"description": "Version two"}, headers=EDITOR).json()

    assert edited["contentVersion"] == 2
    assert [person["email"] for person in edited["contributors"]] == ["editor@test"]
    assert edited["submittedBy"] is None and edited["approvedBy"] is None
    # The writer of version 1 may approve version 2.
    client.post(f"{url}/mark-in-review", headers=EDITOR)
    assert client.post(f"{url}/approve", headers=WRITER).status_code == 200


def test_the_journey_writer_cannot_approve_it(client: TestClient) -> None:
    from test_journeys import approved_poem, journey_input

    poem = approved_poem(client)
    journey = client.post("/api/journeys", json=journey_input(poem["poem"]["externalId"]), headers=WRITER).json()
    url = f"/api/journeys/{journey['id']}"
    client.post(f"{url}/mark-in-review", headers=EDITOR)

    for headers in (WRITER, EDITOR):
        refused = client.post(f"{url}/approve", headers=headers)
        assert refused.status_code == 409 and "another editor approves it" in refused.json()["detail"]
    assert client.post(f"{url}/approve", headers=APPROVER).json()["approvedBy"]["email"] == "approver@test"


def test_an_admin_runs_the_whole_chain_alone(client: TestClient, tmp_path, monkeypatch) -> None:
    """One person, working alone: write, mark in review, approve, publish."""
    monkeypatch.setattr(settings, "published_guides_dir", tmp_path / "exports")
    monkeypatch.setattr(settings, "guides_dir", tmp_path / "guides")
    guide = client.post("/api/guides/new", json=POEM).json()
    url = f"/api/guides/{guide['id']}"
    assert client.post(f"{url}/mark-in-review").json()["status"] == "in_review"

    approved = client.post(f"{url}/approve")

    assert approved.status_code == 200, approved.text
    assert approved.json()["approvedBy"]["email"] == "admin@localhost"
    # Nothing blocks the admin's approve button, although they wrote it.
    assert client.get(url).json()["youWorkedOnThis"] is False
    assert client.post(f"{url}/publish").status_code == 200
    assert client.get(url).json()["publishedBy"]["email"] == "admin@localhost"


def test_an_admin_approves_their_own_journey(client: TestClient) -> None:
    from test_journeys import approved_poem, journey_input

    poem = approved_poem(client)
    journey = client.post("/api/journeys", json=journey_input(poem["poem"]["externalId"])).json()
    url = f"/api/journeys/{journey['id']}"
    client.post(f"{url}/mark-in-review")

    approved = client.post(f"{url}/approve")

    assert approved.status_code == 200, approved.text
    assert approved.json()["approvedBy"]["email"] == "admin@localhost"


def test_a_publisher_still_hands_their_work_to_someone_else(client: TestClient) -> None:
    set_role("pub@test", "publisher")
    publisher = as_user("pub@test")
    guide = client.post("/api/guides/new", json=POEM, headers=publisher).json()
    url = f"/api/guides/{guide['id']}"
    client.post(f"{url}/mark-in-review", headers=publisher)

    own = client.post(f"{url}/approve", headers=publisher)

    assert own.status_code == 409 and "another editor approves it" in own.json()["detail"]
    assert client.get(url, headers=publisher).json()["youWorkedOnThis"] is True


# New guide in the Studio


def test_an_editor_starts_a_guide_from_the_poem_text(client: TestClient) -> None:
    created = client.post("/api/guides/new", json=POEM, headers=EDITOR)

    assert created.status_code == 200, created.text
    guide = created.json()
    assert (guide["externalId"], guide["status"], guide["contentVersion"]) == ("a_small_poem_guide", "draft", 1)
    assert guide["poem"]["author"] == "Ann Example"
    assert len(guide["poem"]["chunks"]) == 2
    assert guide["sessions"][0]["pages"][0]["type"] == "poem_chunk"
    # The same poem twice is refused.
    assert client.post("/api/guides/new", json=POEM, headers=EDITOR).status_code == 409
    # Once approved, it exports as valid guide JSON.
    assert approve(client, f"/api/guides/{guide['id']}/approve").status_code == 200
    exported = client.get(f"/api/guides/{guide['id']}/export").json()
    assert validate_json_schema(exported, "guided-plan.schema.json") == []


def test_a_new_guide_needs_text(client: TestClient) -> None:
    assert client.post("/api/guides/new", json={**POEM, "text": "\n\n  \n"}, headers=EDITOR).status_code == 422
    assert client.post("/api/guides/new", json={**POEM, "title": "!!!"}, headers=EDITOR).status_code == 422


# Users


def test_admins_add_and_change_users(client: TestClient) -> None:
    added = client.post("/api/users", json={"email": " Mia@Test ", "role": "editor"})
    assert added.status_code == 200, added.text
    user = added.json()
    assert (user["email"], user["name"], user["role"], user["addedBy"]) == ("mia@test", "Mia", "editor", "admin@localhost")
    assert client.post("/api/users", json={"email": "mia@test"}).status_code == 409

    changed = client.patch(f"/api/users/{user['id']}", json={"role": "publisher", "name": "Mia Rossi"}).json()
    assert (changed["role"], changed["name"]) == ("publisher", "Mia Rossi")
    assert client.get("/api/me", headers=as_user("mia@test")).json()["role"] == "publisher"
    client.patch(f"/api/users/{user['id']}", json={"active": False})
    assert client.get("/api/guides", headers=as_user("mia@test")).status_code == 403
    assert client.patch(f"/api/users/{user['id']}", json={"role": "boss"}).status_code == 422


def test_the_studio_keeps_an_admin(client: TestClient, monkeypatch) -> None:
    users = {user["email"]: user for user in client.get("/api/users").json()}
    me = users["admin@localhost"]

    assert client.patch(f"/api/users/{me['id']}", json={"active": False}).status_code == 409
    assert client.patch(f"/api/users/{me['id']}", json={"role": "editor"}).status_code == 409

    monkeypatch.setattr(settings, "studio_admin_emails", "boss@test")
    client.get("/api/me", headers=as_user("boss@test"))
    boss = {user["email"]: user for user in client.get("/api/users").json()}["boss@test"]
    assert (boss["role"], boss["locked"]) == ("admin", True)
    locked = client.patch(f"/api/users/{boss['id']}", json={"role": "editor"})
    assert locked.status_code == 409 and "STUDIO_ADMIN_EMAILS" in locked.json()["detail"]


def test_waiting_users_are_listed_first(client: TestClient) -> None:
    set_role("waiting@test", None)
    users = client.get("/api/users").json()
    assert users[0]["email"] == "waiting@test" and users[0]["role"] is None


# Activity log


def test_the_activity_log_names_who_did_what(client: TestClient) -> None:
    guide = client.post("/api/guides/new", json=POEM, headers=WRITER).json()
    url = f"/api/guides/{guide['id']}"
    page = guide["sessions"][0]["pages"][0]
    for title in ("One", "Two", "Three"):
        client.patch(f"/api/pages/{page['id']}", json={"title": title}, headers=WRITER)
    client.post(f"{url}/mark-in-review", headers=WRITER)
    client.post(f"{url}/review-comments", json={"targetType": "guide", "comment": "Tighten day 1."}, headers=EDITOR)

    entries = client.get("/api/activity", params={"objectType": "guide", "objectId": guide["id"]}).json()

    actions = [(entry["action"], entry["actorEmail"]) for entry in reversed(entries)]
    # A run of edits by one person is one entry.
    assert actions == [("created", "writer@test"), ("edited", "writer@test"),
                       ("marked_in_review", "writer@test"), ("added_note", "editor@test")]
    assert entries[0]["objectLabel"] == "A Small Poem"
    assert client.get("/api/activity", headers=EDITOR).status_code == 200


# Cloudflare Access


@pytest.fixture
def cloudflare(monkeypatch):
    """Cloudflare mode, with tokens signed by a key made for the test."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(settings, "auth_mode", "cloudflare")
    monkeypatch.setattr(settings, "cf_access_team_domain", "bamba.cloudflareaccess.com")
    monkeypatch.setattr(settings, "cf_access_aud", "aud-tag")
    keys = SimpleNamespace(get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key()))
    monkeypatch.setattr(auth, "_keys", lambda issuer: keys)

    def token(email: str | None = "ana@test", aud: str = "aud-tag", expires: int = 600, signer=key) -> str:
        claims = {"aud": [aud], "iss": "https://bamba.cloudflareaccess.com", "exp": int(time.time()) + expires}
        if email:
            claims["email"] = email
        return jwt.encode(claims, signer, algorithm="RS256")

    return token


def test_a_valid_access_token_signs_in(client: TestClient, cloudflare) -> None:
    me = client.get("/api/me", headers={"Cf-Access-Jwt-Assertion": cloudflare("Ana@Test")})

    assert me.status_code == 200 and me.json()["email"] == "ana@test"
    assert me.json()["signOutUrl"] == "/cdn-cgi/access/logout"
    # New through Access: waits for a role.
    waiting = client.get("/api/guides", headers={"Cf-Access-Jwt-Assertion": cloudflare("ana@test")})
    assert waiting.status_code == 403 and waiting.json()["detail"]["code"] == "no_role"
    # The dev header means nothing here.
    assert client.get("/api/me", headers={"X-Studio-Dev-User": "admin@localhost"}).status_code == 401


def test_bad_access_tokens_are_refused(client: TestClient, cloudflare) -> None:
    other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    for token in (cloudflare(aud="another-app"), cloudflare(expires=-60), cloudflare(email=None),
                  cloudflare(signer=other_key), "not-a-token"):
        response = client.get("/api/me", headers={"Cf-Access-Jwt-Assertion": token})
        assert response.status_code == 401, token
        assert response.json()["detail"]["code"] == "signed_out"
    assert client.get("/api/guides").status_code == 401


def test_the_cookie_works_too(client: TestClient, cloudflare, monkeypatch) -> None:
    monkeypatch.setattr(settings, "studio_admin_emails", "ana@test")
    client.cookies.set("CF_Authorization", cloudflare("ana@test"))
    try:
        assert client.get("/api/guides").status_code == 200
    finally:
        client.cookies.clear()


def test_the_studio_refuses_to_start_without_access_settings(monkeypatch) -> None:
    monkeypatch.setattr(settings, "auth_mode", "cloudflare")
    monkeypatch.setattr(settings, "cf_access_aud", "")
    with pytest.raises(RuntimeError, match="CF_ACCESS_AUD"):
        auth.check_auth_settings()
    monkeypatch.setattr(settings, "auth_mode", "open")
    with pytest.raises(RuntimeError, match="AUTH_MODE"):
        auth.check_auth_settings()


def test_changes_from_another_site_are_refused(client: TestClient) -> None:
    cross = {"Sec-Fetch-Site": "cross-site"}
    refused = client.post("/api/guides/new", json=POEM, headers=cross)
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "cross_site"
    # Reading is fine, and the Studio's own pages are same-origin.
    assert client.get("/api/guides", headers=cross).status_code == 200
    assert client.post("/api/guides/new", json=POEM, headers={"Sec-Fetch-Site": "same-origin"}).status_code == 200
