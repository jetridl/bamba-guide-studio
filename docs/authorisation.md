# Sign-in, roles and the activity log

Cloudflare Access decides **who can reach** the Studio. The Studio decides **what
each person may do**, with three roles. Every rule is enforced by the API; the
interface only hides what a role cannot use.

## Roles

| | Editor | Publisher | Admin |
|---|:-:|:-:|:-:|
| Read everything, see the activity log | ✓ | ✓ | ✓ |
| Start a guide in the Studio (**New guide**), start a Journey | ✓ | ✓ | ✓ |
| Edit guides and Journeys, write and close review notes | ✓ | ✓ | ✓ |
| Mark in review, save a version | ✓ | ✓ | ✓ |
| Approve another person's work | ✓ | ✓ | ✓ |
| Approve your own work | | | ✓ |
| Publish, Download JSON | | ✓ | ✓ |
| Import guide JSON or review JSON | | ✓ | ✓ |
| Refresh from `guides/json` and `guides/journeys` (the only manual way to set a version) | | ✓ | ✓ |
| Use as latest (bring back an older version), delete a guide | | ✓ | ✓ |
| Add people, set roles, switch people off | | | ✓ |

Each role includes everything the one before it can do.

### The two-person rule

Whoever changed a version, or marked it in review, cannot approve it. Another
editor (or a publisher who did not work on it) approves.

An **admin is outside this rule**, so a Studio with one person still works: an
admin writes, marks in review, approves and publishes alone. The log still
records every step under their name, so the chain stays readable. Editors and
publishers keep the rule.

The Studio records, for the current version of every guide and Journey:

- **contributors**: everyone who changed it (edits, accepted suggestions, starting it, bringing back an older version),
- **submitted by**: who marked it in review,
- **approved by** and **published by**.

A new version (the first edit after publishing) starts with only the person who
made that edit. Importing a file or Refresh starts with nobody, because the words
came from outside the Studio. Writing or closing a note is not a change to the words.

Review notes are signed with the signed-in person's name.

### The activity log

**Activity** (in the account menu, top right) lists who started, edited, marked in
review, approved, published, downloaded, imported, refreshed or restored what, every
note added, closed or reopened, and every change to users. A run of edits by one
person to one item within half an hour is one line. Everyone with a role can read it.

## How sign-in works

On every request Cloudflare Access adds a signed token (`Cf-Access-Jwt-Assertion`,
also the `CF_Authorization` cookie). The backend checks its signature against your
Zero Trust team's public keys, its audience (the Access application's AUD tag) and
its expiry, and takes the email from it. It never trusts a plain email header.
A token without an email (a service token) gets no role.

- Someone who passes Access but is not yet a Studio user is recorded and sees
  "You don't have a role in the Studio yet". They appear on **Users** under
  *Waiting for a role*.
- Emails in `STUDIO_ADMIN_EMAILS` are always admins and can never be demoted or
  switched off from the Studio. The Studio also keeps at least one admin.
- **Sign out** (account menu) goes to Cloudflare's `/cdn-cgi/access/logout`.
- When an Access session ends, the Studio says so and asks you to reload.
- A change (anything but reading) that the browser marks as coming from another
  site is refused, because the sign-in cookie travels with every request.
- `/api/health` stays open, for the container health check. Everything else under
  `/api/` needs a signed-in user with a role.

The backend refuses to start in Cloudflare mode without `CF_ACCESS_TEAM_DOMAIN`
and `CF_ACCESS_AUD`, so a missing setting can never leave it open.

## Setting it up on the server

1. In **Cloudflare Zero Trust → Access → Applications**, open the application that
   protects `studio.bambapoetry.app` (it must cover the whole hostname, `/api/*` included).
   - Copy the **Application Audience (AUD) Tag** (application *Overview* / *Basic information*).
   - Your **team domain** is shown under *Settings → Custom pages* (or *Team name*):
     `<team>.cloudflareaccess.com`.
   - Keep the policy as the allowlist of people who may reach the Studio.
2. On Hetzner, add three lines to `/opt/bamba-studio/.env` (`chmod 600` stays):

   ```text
   CF_ACCESS_TEAM_DOMAIN=<team>.cloudflareaccess.com
   CF_ACCESS_AUD=<the AUD tag>
   STUDIO_ADMIN_EMAILS=<your email>
   ```

   `compose.prod.yml` refuses to start without them and sets `AUTH_MODE=cloudflare`.
   The deployment's `docker compose config` check stops a release early while any is
   missing, before the running Studio is touched; add them, then deploy again.
3. Deploy (or `sudo docker compose --env-file .env -f compose.prod.yml up -d --wait`).
   Startup applies migration `0010_users_roles_activity`.
4. Open the Studio. You are signed in as an admin. Existing guides and Journeys
   keep their status; nobody is recorded as having worked on them yet.

## Adding and removing people

- **Add:** put their email on the Access allowlist. Either add them on **Users**
  with a role, or let them open the Studio once and give them a role under
  *Waiting for a role*.
- **Change a role or name:** **Users** → the person.
- **Remove:** take them off the Access allowlist, and **Switch off** on **Users**
  (that stops them in the Studio at once, even with a live Access session).

The Studio does not read the Cloudflare allowlist itself, so it needs no
Cloudflare API token.

## On a laptop (dev mode)

Without Cloudflare in front, set `AUTH_MODE=dev`. Sign-in is not checked: every
request is `DEV_USER_EMAIL` (default `admin@localhost`), an admin. To act as
someone else, send `X-Studio-Dev-User: name@example.com`; a new name starts as an
editor. The header means nothing in Cloudflare mode. Local `docker-compose.yml`
uses dev mode; never expose it to a network others use.
