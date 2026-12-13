# Bamba Guide Studio

Desktop-first editorial tool for importing, editing, reviewing, validating, approving, and exporting curated guided poem plans and Guided Journeys for the Bamba mobile app.

Guide generation is out of scope. Guide Studio imports, edits, reviews, validates, approves, and exports.

Editorial sources and loading instructions live in [guides](guides/README.md).
Use the [guide authoring standard](docs/guide-authoring-standard.md) when writing
or reviewing guides and Journeys.

## Stack

Backend:
- FastAPI
- SQLAlchemy
- Alembic
- PostgreSQL

Frontend:
- Vite
- React
- TypeScript
- Tailwind
- shadcn/ui
- react-router

## Run with Docker Compose

One command starts Postgres, the API, and the web app:

```bash
docker compose up -d --build
```

Open:

```text
http://localhost:8090
```

- The backend runs `alembic upgrade head` on every start, so a new or existing database is always migrated.
- nginx serves the web app and forwards `/api` to the backend, so there is no CORS setup.
- Postgres has no host port. Only the backend can reach it.
- `exports/` and `guides/` are mounted into the backend. It loads the approved guides on start (see [Loading published guides](#loading-published-guides)), and **Publish** writes into them.

### From your phone

The Studio is built for a laptop and a phone. Write and shape a guide on the
laptop; read it through, edit its words, settle review notes, approve and
publish from the phone.

The web app calls `/api` on its own origin, so nothing needs configuring:

1. Find the Mac's address on your network, for example with
   `ipconfig getifaddr en0`.
2. Open `http://<that address>:8090` on the phone, on the same Wi-Fi.

In development, `npm run dev` listens on the network too and proxies `/api` to
`http://127.0.0.1:8000`, so `http://<that address>:5173` works the same way.
Set `STUDIO_API_TARGET` if the API runs somewhere else.

Publish writes persistent exports on the Studio host. On Hetzner, it also commits
and pushes automatically to the private `jetridl/bamba-content` repository. Failed
pushes retain the export and retry every 60 seconds; the phone shows sync status.
See [automatic content publishing](docs/content-publishing.md) for setup and migration.

What the phone deliberately leaves to the laptop: adding, deleting and
reordering pages, changing a page type, linking chunks, reordering a Journey's
poems, and starting a new Journey. Each of those says on screen where to do it
instead. Importing a guide or a review works on the phone, but picking a file
is easier on the laptop.
- Data lives in the `postgres_data` volume. `docker compose down` keeps it; `docker compose down -v` deletes it.

Settings (put them in a `.env` file next to `docker-compose.yml`, or set them in the shell):

| Variable | Default | Use |
| --- | --- | --- |
| `STUDIO_PORT` | `8090` | Host port for the web app. |
| `STUDIO_UID` / `STUDIO_GID` | `1000` / `1000` | User the backend runs as, so files it publishes belong to you. Docker Desktop on macOS ignores this. On Linux, set them to the output of `id -u` and `id -g`. |
| `POSTGRES_PORT` | `5432` | Local development only (`docker-compose.dev.yml`): host port for Postgres, bound to `127.0.0.1`. Change it if 5432 is in use. |
| `POSTGRES_USER` / `POSTGRES_PASSWORD` / `POSTGRES_DB` | `bamba` / `bamba` / `bamba_guide_studio` | Database credentials. Set a real password before you deploy anywhere shared. |
| `AUTH_MODE` / `DEV_USER_EMAIL` | `dev` / `admin@localhost` | Local Compose does not check sign-in: everyone is `DEV_USER_EMAIL`, an admin. Never expose it to a network others use. |

## Hetzner production deployment

Pushes to `master` deploy automatically through GitHub Actions after backend,
frontend and deployment checks pass. See [automated deployment](docs/github-actions-deployment.md)
for credentials, the deployment switch, backups, verification and recovery.

Use the standalone [compose.prod.yml](compose.prod.yml) for Hetzner. It runs
prebuilt Linux AMD64 images and publishes nginx only on `127.0.0.1:8080`, ready
for a host-installed Cloudflare Tunnel at `studio.bambapoetry.app`. PostgreSQL
and FastAPI remain private. Published content persists in a separate runtime directory
configured with `STUDIO_EXPORTS_DIR`; see [content publishing](docs/content-publishing.md).

Build and package images on the Mac with `bash scripts/build-production.sh`.
Follow [the deployment runbook](docs/hetzner-deployment.md) and
[content migration](docs/content-publishing.md) to transfer and load
them, prepare secrets and content, verify startup, and back up the database.
The local Compose command above is for local/LAN use. Production always uses
`docker compose --env-file .env -f compose.prod.yml ...`.

## Local Development

Start only Postgres, published on `127.0.0.1:5432`:

```bash
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres
```

If port 5432 is in use, add `POSTGRES_PORT=55432` before the command, and use that port in `DATABASE_URL`.

Install backend dependencies:

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a backend `.env`. A laptop has no Cloudflare in front, so set `AUTH_MODE=dev`: the backend then treats every request as `DEV_USER_EMAIL`, an admin (without it, the backend refuses to start):

```text
DATABASE_URL=postgresql+psycopg://bamba:bamba@localhost:5432/bamba_guide_studio
AUTH_MODE=dev
```

To try another role in dev mode, send the header `X-Studio-Dev-User: someone@example.com` (a new name starts as an editor). See [Users and roles](#users-and-roles).

Run migrations:

```bash
cd backend
source .venv/bin/activate
alembic upgrade head
```

Start backend:

```bash
cd backend
source .venv/bin/activate
uvicorn app.main:app --reload
```

Start frontend:

```bash
cd frontend
npm run dev
```

Open:

```text
http://localhost:5173
```

## Users and roles

Cloudflare Access decides who can reach the Studio; the Studio gives each person a role:

- **Editor:** starts guides in the Studio (**New guide**) and Journeys, edits, writes and closes review notes, marks work in review, and approves other people's work.
- **Publisher:** also publishes, downloads JSON, imports guide or review files, uses **Refresh**, and brings back older versions. Only a publisher brings files into the Studio.
- **Admin:** also adds people and sets their roles on **Users** (account menu, top right).

Whoever changed a version or marked it in review cannot approve it: a second person does. **Activity** (account menu) shows who did what, and when. Setup, the server settings and dev mode are in [docs/authorisation.md](docs/authorisation.md).

## Editorial Workflow: guides

A guide moves from a draft file to the app like this. `<slug>` is `<author-name>--<poem-title>`, for example `william-blake--the-tyger`.

```text
bamba-content/inputs/guides/<slug>/guided_plan.json  agent-authored draft
        │  Commit/push main, then Refresh fetches the input
        ▼
Studio database                                  edit, review, validate, approve
        │  Publish: Studio saves its approved export; the remote input stays intact
        ▼
exports/curated_poems/<slug>/guided_plan.json    persistent approved copy
        │  Hetzner automatically commits/pushes to bamba-content main
        │  Bamba: ./tool/flutter run/build fetches and registers latest assets
        ▼
Bamba app bundle
```

### A new guide

1. Save the draft in `bamba-content/inputs/guides/<slug>/guided_plan.json`, validate it with that repository’s `tools/validate_inputs.py`, then commit and push to `main`. Give `poem.id` the stable ID the app will use (for example `the_tyger`); it does not have to match the slug.
2. Click **Refresh** on the guide list (publishers). On the authoritative host, Studio first fetches `bamba-content/main` and loads its input guides as drafts. (Or open `/guides/import` and paste the JSON.) See [Versions](#versions) for files of a guide Studio already holds. Editors start a guide with **New guide** instead: title, poet, year and the poem's text; the Studio makes one chunk per stanza and a first session with the whole poem.
3. Edit sessions and pages in `/guides/:guideId`. Page changes autosave. Every edit drops an approval the guide already had, so approve it again before you publish.
4. Review notes. Anyone can write a note in the Studio: open a page's **Notes** tab and choose **Add a note**, about that page or the whole guide, with a kind (note, suggestion, warning, or blocking), a topic, and your name (the browser remembers it). A review file can also be imported from `/guides/:guideId/reviews/import`. Close each note with **Resolve** or **Dismiss**, or **Accept** a note that suggests new wording (Accept rewrites the text). **Reopen** brings a closed note back.
5. Validate from the bottom bar. When the draft is ready, the writer clicks **Mark in review**. A second editor then approves it, once no blocking issues remain and every review note is closed (accepted, resolved or dismissed).
6. Click **Publish**. Studio checks the guide again, writes `exports/curated_poems/<slug>/guided_plan.json`, and maintains its local `guides/json/` link. The remote input is preserved. The guide's status becomes `exported`.
7. On the authoritative Hetzner instance, Studio automatically commits and pushes approved exports to bamba-content. If GitHub is unavailable, exports stay safe and Studio retries automatically. Wait for **Synced** before building.
8. In the Bamba repo, use `./tool/flutter run` or `./tool/flutter build …`. It fetches latest content and registers new assets automatically. There is no content pin to update. Local development Studios have automatic pushing disabled.

**Download** saves the same JSON through the browser and writes nothing to the repo.

### A guide the app already ships

The guide is already in the Studio, because the backend loads it from `exports/` (see below). Edit it there. The first edit moves the guide to the next version number by itself, back in review. Then approve and click **Publish**. Studio finds the folder that holds the same guide ID (or poem ID) and replaces its `guided_plan.json`. Studio pushes automatically; the next app build fetches the update.

### What Publish protects

- It writes nothing unless the guide is approved and passes validation.
- An edit drops the approval. The moment you change the words, the structure, or the order of an approved guide, it goes back to `in_review`, **Publish** and **Download JSON** turn off, and the guide waits for a new approval. A draft stays a draft and a guide in review stays in review. Accepting a review suggestion counts as an edit.
- **Approval has two gates.** A guide can be approved only from **In review**, and only when every review note is closed: accepted, resolved or dismissed. Even a suggestion or a plain note blocks approval until someone closes it.
- **The team flow:** one editor writes the draft and marks it in review; a second editor approves it; the publisher looks over approved guides for structure and formatting and publishes. The **In review** filter on the guide list is the approval queue, and **Approved** is the publishing queue. Cloudflare Access identifies the editor, and Studio enforces a separate approver for editors and publishers. An admin is outside that rule, so one person can write, mark in review, approve and publish alone. See [docs/authorisation.md](docs/authorisation.md).
- **Anything new on an approved guide sends it back to review:** an edit, an accepted suggestion, a new note (written in the Studio or imported), or a reopened note. On a draft these leave it a draft. When the notes on an unchanged published version are closed and it is approved again, it returns to `exported`.
- A published version is fixed. The first edit to a published (or saved) version moves the latest copy to the next free version number, above every saved version and the one in `exports/`. Further edits stay on that number until it is published. The editor shows the new number as you type. You never set the number in Studio; the API refuses a `contentVersion` change.
- The version in `exports/` never goes down. Publish refuses a version lower than the published one.
- A version is published once. Publish refuses the version that `exports/` holds already, even with the same content. The Publish sheet shows this, turns off **Publish**, and names the version your next edit starts.
- One version number keeps one content. Because an edit always leaves a fixed version first, a saved version never changes.
- It refuses to write into a folder that holds a different guide.
- It replaces a file in `guides/json/` only when that file is a link or a draft of the same guide. Otherwise it leaves the file alone and shows a warning.
- It writes the file in one step, so a failed write never leaves half a file. The status changes only after the file is saved.
- The first Publish of a new version of a shipped guide can produce a large Git diff, because Studio writes the keys in its own order. The content changes are small: `status` becomes `exported`, `roundType: "readThrough"` becomes `null` (the app shows it the same way), and sessions list their `chunkIds` (the app ignores them).

Do not re-import a shipped guide to start an edit. Import replaces the Studio copy and sets it back to draft. Keep every poem, stanza, line and chunk ID: the app keys saved progress by them.

The app refreshes higher authored guide versions at startup, while preserving a plan that is currently being learned (including an archived learning plan). Bundled poem covers load separately from stored plans. See [the integration spec](docs/flutter-guided-plan-json-integration-spec.md#app-runtime-behaviour).

### Loading published guides

When the backend starts, it reads every `exports/curated_poems/*/guided_plan.json`. Production **Refresh** fetches `bamba-content/main` and reads `inputs/guides/*/guided_plan.json`. A local Studio can read a checkout through `CONTENT_INPUTS_DIR` while keeping publishing disabled; an unconfigured local Studio retains `guides/json/*.json` loading. All use the same version rules:

- **A new input guide:** Studio imports it as a draft and keeps the file as a saved version. Input statuses must be `draft` or `in_review`; they cannot grant approval. Already-approved local export fixtures retain their approval only when validation passes.
- **A new version of a guide Studio holds** (by guide ID): Studio adds it as a read-only saved version. If it is the highest version, it also becomes the latest copy, and Studio keeps the old latest copy as a saved version first.
- **A version Studio holds already, with the same content:** skipped.
- **A version Studio holds already, with different content:** not added. The Refresh notice says so and names the version to use instead.
- **A file with a new guide ID for a poem Studio holds:** not added. The Refresh notice says so.
- **Unsaved changes in the latest copy** (only older data can have them, because an edit leaves a saved version first): Studio keeps the changes, back in review, under the next free number, and the file's version is saved below it. Use **Use as latest** on the file's version to continue from it.
- **A file Studio cannot read:** skipped, and the other files still load.

Refresh reports files it cannot load, including reused version numbers and missing covers. A remote fetch failure is visible and does not silently fall back to an older cache. `LOAD_PUBLISHED_GUIDES=false` disables startup fixture loading; it does not disable explicit Refresh. See [content publishing](docs/content-publishing.md) for configuration and recovery.

### Versions

Each guide has one copy you edit (**Latest**) and any number of read-only saved versions. The number in the `guide.version` field names one content only, so a saved version never changes. The latest copy always has the highest version number.

- **Refresh**, **Publish** and **Save version** add saved versions. Save version keeps the latest copy under its current number; the next edit then starts the next number.
- Studio numbers versions by itself: an edit to a published or saved version starts the next one, which needs approval before Publish. An agent can choose a number in a repository input and bring it in with **Refresh** (below).
- Open **Version history** from the guide's actions menu to read any version.
- To edit an older version, open it and choose **Use as latest**. It comes back under the next free number, in review, so you approve it and can publish it again. Studio first keeps the latest copy as a version of its own, so nothing is lost.
- To publish an agent-authored revision: push the input with a higher `guide.version`, click **Refresh**, review and independently approve it, then click **Publish**. Refresh makes the highest version the latest copy while preserving its predecessor.
- When the latest copy is not in `exports/` yet, the guide list shows **New version** beside the status, and the editor shows **Not published**.
- Only the newest published version is in `exports/`. Older versions live in Studio's database and in Git history.
- All versions share one poem record. Only the newest version can change the poem's text and chunks.

See [exports/README.md](exports/README.md) for the naming rules and the app checkout. `example-guided-plan.json` is a test fixture, not a source for a shipped guide.

### Guide format

- Exports use `schemaVersion: 2`: top-level `stanzas` and `lines`, and chunks that list `lineIds`. `schemas/guided-plan.schema.json` is a byte-identical copy of the app's schema.
- Import accepts v2 (for example a guide copied from the app assets) and the older v1 format (`schemas/guided-plan-v1.schema.json`). v2 imports keep stanza, line and chunk IDs, page `metadata` and `estimatedSeconds`. v1 imports are converted on export.
- To change a poem the app already ships, import its canonical approved JSON from `exports/curated_poems/` (or its `guides/json/` symlink). Preserve the IDs: the app keys saved progress by poem and chunk ID.
- The app reads only a page's own `chunkIds`. If a game or `poem_chunk` page uses its session's chunks in Studio, the export writes those chunk IDs onto the page.
- The app cannot render `full_chunk_typing_game`, `whole_poem`, or `recap_previous` yet. Studio still lets you author them, but they are blocking validation issues, so a guide that uses them cannot be approved or exported.

See [the integration spec](docs/flutter-guided-plan-json-integration-spec.md) for the full contract.

### Reader-text guides

A poem still in copyright ships without its words: the student adds the text in the app, which
matches it against a fingerprint. Authoring: [writing a reader-text guide](docs/reader-text-guide-notes.md).

- Such a guide exports `schemaVersion: 3` (`schemas/guided-plan-v3.schema.json`, a copy of the app's
  schema) with `poem.textSource: "reader"`, a `readerText` fingerprint and per-line `wordCount` /
  `edgeNumbers`, and no `poem.text` or `lines[].text`. Bundled guides keep exporting version 2.
- Import and Refresh accept version 3 inputs. Open **Poem text** in the guide's actions menu to set the
  edition name, an optional direct source link (https on the approved poetry and education hosts listed
  in `backend/app/services/reader_text/edition.py`, kept in step with the Bamba app)
  and the **edition text**: the poem as students hold it, one line per line, a blank line between
  stanzas, `## ` before a stanza title. An edition that does not match the input's fingerprint is
  refused unless you choose to rebuild the fingerprint.
- The edition text is private. It lives only in the database (`poems.edition_text`) and is used to
  check the fingerprint, scan for quotations and fill the preview. It is never exported, published,
  logged or listed. Never commit a copyrighted poem's text to any repository, issue or test fixture.
- Validation runs every check of bamba's copyright brief (`docs/studio/copyright-validation.md`) on the
  guide as it exports, so approval, export and publish refuse a guide with any of them: `quotes_poem`
  (four or more consecutive poem words in any reader-facing field or metadata; the title is exempt),
  `initials_key`, placeholder errors, `whole_poem_body`, `reader_text_stale` / `line_shape_stale`,
  `edition_line_count` / `edition_unusable`, `source_link_host`, `schema`, and text under `poem` or
  `lines`. Publish re-checks the exact file it writes. Journey validation applies `journey_quotes_poem`
  to every Journey that includes a reader-text poem.
- The checks come from `backend/app/services/reader_text/bamba_words.py`, vendored unchanged (except the
  fold-table path) from bamba's `tool/reader_text/`. `backend/tests/test_reader_text_vectors.py`
  reproduces bamba's shared vectors; copy `vectors.json` again whenever the module is updated.

## Editorial Workflow: Guided Journeys

1. Open **Journeys** in the top bar and choose **New Journey**.

   To start from an agent-authored file, push `bamba-content/inputs/journeys/<journey_id>/journey.json` and click **Refresh** on the Journeys page. Production Studio fetches the input snapshot and loads its poem guides before its Journeys:
   - It adds each Journey it does not hold yet. Input files must be `draft` or `in_review` and load as unapproved work.
   - It adds a new version of a Journey it holds as a read-only saved version. The highest version becomes the latest copy. If the latest copy has changes that are in no saved version (only older data can), Studio keeps them, back in review, under the next free number instead.
   - It skips a version it holds with the same content, and lists a version it holds with different content as a problem.

   Every poem must be in Studio or have an input guide in the same snapshot; Journey Refresh loads those guides first. The page lists any file it cannot import, with the reason.
2. Enter a stable Journey ID (letters, numbers, `-` and `_`; it cannot change after the first save), title, subtitle, and curator.
3. Under **Cover image**, enter the image file name (for example `cover.jpg`; `.png`, `.jpg`, `.jpeg` or `.webp`, no folders) and a description of the image for screen readers. Studio stores only the name and the description. Put new artwork beside the input JSON, or reuse an existing published cover by filename. Refresh retains it with the imported version. A Journey without a cover cannot be approved or published.
4. Write the Journey Introduction and the optional closing text. Leave a blank line between paragraphs.
5. Add poems. Only poems with an approved or exported guide can be added; the API refuses any other poem. Drag poems, or use **Up** and **Down**, to set the order. Write a Journey Note for each poem.
6. Save. The Validation panel lists what still blocks approval, for example a missing note or a cover without a description.
7. Mark in review. A second editor then approves it: Studio approves a Journey only from **In review**, and only when every review note is closed. Journeys have the same review notes as guides, under **Review notes** near the end of the Journey page: about the whole Journey or one poem, closed with **Resolve** or **Dismiss**. A new or reopened note on an approved Journey sends it back to review, and an open blocking note stops publishing. Journeys follow the same steps as guides: the main button reads **Mark in review** on a draft, **Approve** in review, and **Publish** once approved.
8. Click **Publish**. Studio checks the Journey again and refuses to publish when:
   - a poem's guide is not published to `exports/curated_poems/` yet (the app hides a Journey with a poem it does not bundle),
   - the cover image is unavailable in the imported version, a legacy local draft, or the existing export,
   - the published file already holds this version, or a higher one (a version is published once; save a change to start the next one).

   Then it writes the canonical files and links the draft to them:

   ```text
   exports/journeys/<journey_id>/journey.json   canonical file, status "exported"
   exports/journeys/<journey_id>/cover.jpg      copied from imported-version artwork or a legacy draft
   guides/journeys/<journey_id>/journey.json    symlink to the canonical file
   guides/journeys/<journey_id>/cover.jpg       symlink to the published copy
   ```

   Other files in `guides/journeys/<journey_id>/`, such as notes, stay as they are.
9. Hetzner automatically pushes the published snapshot to bamba-content. The next `./tool/flutter run/build …` fetches and registers it. The app links `exports/journeys` as `assets/journeys`. Failed pushes retry without another Publish.

**Download** still saves `<journey_id>_journey.json` without publishing it.

When the backend starts, it loads approved `exports/journeys/*/journey.json` fixtures after the guides. Explicit production Refresh fetches unapproved repository inputs. Legacy local folder loading remains available when no input source is configured.

Studio numbers Journey versions by itself, as it does for guides. A published or saved version never changes: the first saved change to it moves the Journey to the next free version number (above every saved version and the one in `exports/journeys/`) and back to in review, so you approve and publish the new version in turn. As with guides, any saved change sends an approved Journey back to in review, while a draft stays a draft and a Journey in review stays in review. Further saves stay on that number until it is published. Saving without a change keeps the status. The Version field is read only, and the API refuses any other `version`; to choose a number by hand, push a `journey.json` with that version in `bamba-content/inputs/journeys/<journey_id>/` and click **Refresh**. The app replaces a bundled Journey only when the version is higher, and it keeps each user's progress.

Journeys keep versions the same way as guides (see [Versions](#versions)). Refresh and Publish keep each version they see, and the latest copy always has the highest version. Open **Version history** from the Journey's actions menu to read one, and choose **Use as latest** to edit it; an older version comes back under the next free number, in review. `exports/journeys/` holds only the newest published version, and its version never goes down. The Journey list shows **New version** when the latest copy is not published yet.

The Journey file format is `schemas/journey.schema.json`, a copy of the app's schema.

## Checks

Backend:

```bash
cd backend
source .venv/bin/activate
pytest
ruff check .
```

Frontend:

```bash
cd frontend
npm run build
npm run lint
```

### Learning chunks and game pages

An authored learning chunk is the complete passage learned in one session: at most six lines, following stanza, rhyme and sentence boundaries. The app’s stanza-based parser is the default for user-added poems; editors can make better literary choices within that limit. Today’s Lines displays the entire chunk.

A practice round is authored as separate pages of one or two lines. Each page links the parent learning chunk through `chunkIds` and selects its lines in `metadata.lineIds`; `splitGamePart` and `splitGameParts` number the round. The editor shows those lines and lets an editor change the selection. Validation blocks missing, repeated, out-of-order or oversized selections. A saved version retains its original structure.

Private edition text can be loaded by an authorised agent directly into Studio’s private edition field from the matching external edition files, using `update_reader_text` with fingerprint rebuilding disabled. Manual pasting is an alternative. Keep edition files outside all repositories and send them only through authenticated or trusted administrative access. Loading text does not grant approval. Exports and public app bundles remain reader-text JSON with shapes, fingerprints and placeholders only; private words never enter Git or logs.
