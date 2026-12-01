# Guide fixtures and repository inputs

Author new guides, Journeys and revised versions in the separate `bamba-content`
repository. Its `inputs/` folder now contains the 16 guide and three Journey
revisions from 1 December 2026. The authored versions, including Longfellow
version 7, are recorded in the [manifest](editorial-revision-2026-12-01.json).

```text
bamba-content/inputs/guides/<author-name>--<poem-title>/guided_plan.json
bamba-content/inputs/journeys/<journey_id>/journey.json
```

Read that repository's `AGENTS.md` and the
[authoring standard](../docs/guide-authoring-standard.md), validate the input
files, then commit and push them to `main`. In production Studio, **Refresh**
fetches the latest inputs and loads their authored versions. **Journey Refresh**
also loads the poem inputs first. Review, obtain independent approval and
Publish as usual. Inputs remain unchanged; Studio pushes its validated exports
back to `bamba-content` for the app's next build.

The links in this Studio checkout's `guides/json/` and `guides/journeys/` point
to its historical approved export fixtures again. They are kept for bootstrap
and tests. They are no longer the primary agent authoring destination. Local
legacy files are still supported when repository input loading is unconfigured.

To preview the content checkout locally, set the backend's `CONTENT_INPUTS_DIR`
to its absolute `inputs` path and leave `CONTENT_SYNC_ENABLED=false`. Refresh
then reads locally without fetching or pushing. For Docker, mount the checkout
read-only and use its container path. Never enable a competing laptop publisher.

The revised prose is approximately 44% shorter, with relevant context and
neighbouring-poem links in place of repetition and routine definitions. See the
[editorial review](editorial-review-2026-12-01.md). Stable IDs, poem text, chunks,
practice rounds, covers and Journey selections were preserved. Auden's guide
remains deferred at the user's request.

The production Studio needs one release adding repository-input Refresh. After
that, input changes require only push and Refresh, without another deployment.
See [content publishing](../docs/content-publishing.md).
