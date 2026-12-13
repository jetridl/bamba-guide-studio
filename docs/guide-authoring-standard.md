# Bamba guide authoring standard

Bamba guides accompany a reader through a poem in the voice of a well-read friend. They are calm, literary, human, reflective, continuous and emotionally warm. The guide brings knowledge to the encounter while leaving the poem larger than its explanation.

This standard applies to individual guides and Journeys. It governs editorial content; it does not add generation, audio, video or dictionary features to the Studio.

## The voice

Write as someone who knows the poem well and is glad to spend time with another reader. Use ordinary, precise language. Let warmth come from attention to the poem and consideration for the reader. Avoid invented personal memories, habitual “I love this,” exaggerated praise, and a running commentary on how gentle the experience is.

Stay near the words. A grip on a rock, an offered arm or a repeated farewell can lead naturally into a larger thought. Begin there before naming a theme. Read the prose aloud: it should sound like a thoughtful person speaking, with varied sentences and enough space for the reader to notice something independently.

Do not turn the poem into advice for living, a diagnosis, a motivational speech or a set of correct answers. Let admiration, discomfort and disagreement remain possible. A reader may find a poem moving without agreeing with its speaker.

## What a guide should offer

Across the guide, give the reader a sense of:

- The poet as a person and writer, through a few relevant, verified details.
- When and where the poem appeared, and any occasion or historical setting that changes our hearing of it.
- Its place among the poet’s other work: a recurring concern, an unusual form, a companion poem, or a change of voice.
- The movement of this particular poem, including something worth hearing in its sound, syntax or images.
- One or two meaningful paths towards other poems, with working links and a reason for following them.

Distribute this knowledge where it becomes useful. A short guide may need only one passage of context; a long one can return to the poet at a later turn. Biography should illuminate the reading rather than interrupt it. Include difficult historical context when it matters, without replacing the poem with a verdict about its author.

Do not invent an occasion, identify an unnamed beloved, attribute an intention, or make a speaker’s experience into a fact about the poet. Distinguish composition, first publication, collection and later revision. If a story about the writing cannot be verified and is unnecessary, leave it out.

## A continuous reading

An individual guide opens inside its poem. It does not welcome readers to poetry, explain Bamba, introduce memorisation as a concept, or assume this is the first guide they have used. It should also make sense when opened outside a Journey.

Follow the poem’s own development. Each passage should add something to the preceding one: a question becomes more difficult, an image changes scale, a pronoun brings someone closer. Avoid four separate paraphrases of the same stanza under headings about sound, meaning, imagery and reading aloud.

Existing page and session IDs must survive a revision. New guides do not have to imitate an existing guide’s page count or supply four commentary pages for every passage. Give a page its own place only when it earns that space. Usually 30–70 words are enough for an observation; 120 words is an upper limit for a commentary page, not a target. A brief paragraph can be complete.

Closings should leave us with this poem’s particular situation or image. Between sessions, a short bridge may carry a thought forward. At the end, a changed first line or a neighbouring poem can offer somewhere to go. Avoid interchangeable farewells, promises that the poem is now permanently learned, and summaries that explain everything again.

## Interpretation and reflection

Offer a reading through evidence in the language. Explain a technical feature only when hearing it changes the experience: what a shorter line does to the breath, for example, rather than a definition of metre followed by a label.

Use uncertainty honestly. “The farewell makes the earlier vows sound more vulnerable” is a reading; “Burns wrote this because he feared abandonment” is an unsupported biographical claim. A symbol can carry several associations. Do not offer a speculative interpretation as the hidden answer, and do not flatten every clear observation into “perhaps.”

Reflection should invite attention rather than test comprehension. Ask one open question at a time. A change of sound, a distance between two images or an unresolved feeling is enough. Personal disclosure is never required: avoid asking readers to recount trauma, bereavement or their hardest season. Do not supply the expected response immediately after asking.

## Words and practice

Ordinary vocabulary definitions belong in the planned dictionary feature. Do not pre-empt it with glossaries, chains of translated words, routine pronunciation tips or explanations of familiar poetic devices. Preserve Scots and other distinctive language without treating it as defective English.

Add a brief clarification only when a reader would otherwise lose an essential connection that the passage cannot supply. Lethe’s connection with forgetting, or the role of Spiritus Mundi in Yeats’s vision, may earn a sentence. “Bonie means lovely” does not need a commentary page.

Practice instructions should be short and functional. Let the interface explain the activity. Commentary should contribute to the reading rather than continually instruct readers to picture, repeat, pause, whisper or remember. Preserve the established chunks and working practice rounds during a prose revision unless a structural change is explicitly part of the task.

A learning chunk is the complete group of new lines learned in one session or day. It contains at most six lines. Keep a stanza of six lines or fewer whole where it makes a coherent passage; split longer stanzas at changes of thought, complete clauses and rhyme groups. Do not cut a rhyme pair merely to make equal-sized chunks. The app’s `ChunkParser` supplies defaults for user-added poems: short stanzas stay whole; longer stanzas are balanced around five lines. Authored guides use editorial judgement within the six-line ceiling. For example, Frost’s four five-line stanzas make four days, Kipling’s eight-line stanzas divide 4 + 4, and Poe’s eleven-line opening stanza works as 5 + 6 so lines 4 and 5 remain together. Record the reason for a deliberate literary break in guide metadata.

New guides use one learning chunk per session. Today’s Lines shows the complete chunk. Each practice round consists of separate authored game pages, each referencing that learning chunk in `chunkIds` and selecting one or two consecutive lines through `metadata.lineIds`. Number the pages with `splitGamePart` and `splitGameParts`, and give each page a stable ID. A game page may use one line to keep the next rhyme pair together. Across a round, cover every new line once in order; do not rely on runtime-only subdivision to make the pages reviewable in Studio. Use `learningChunkPerSession`, `explicitGamePages` and `stanzaAwareLearningChunks` in guide metadata to enable validation. Existing technical split-chunk guides remain compatible and are revised structurally only when requested.

Do not promise a fixed learning time, perfect recall or permanent retention. Do not announce that a reader has learned a stanza because they have reached its final page.

## Other poems and Journeys

Introduce another poem because it extends something already present: a different rose, another kind of captain, a song that survives in someone. Explain that connection in a sentence or two. Prefer a direct text hosted by a reliable literary institution or a primary edition. Do not imply that an external poem has a Bamba guide unless it does.

Links should remain optional doors. The guide must make sense without leaving the app, without having read the other poem, and without having followed a particular Journey.

A Journey has its own continuous movement. Its introduction establishes the company of poems and why this order is interesting. A note makes the next encounter inviting and may recall an image from the preceding poem; it does not repeat the individual guide’s analysis. Its closing leaves the reader with a relationship between the poems rather than a list of achievements.

“First Steps in Poetry” is the place for a modest introduction to learning by heart and using the practice. Other Journeys begin with their poems and shared concerns. Represent the selection accurately: a few English-language writers are an opening into poetry, not a survey of the world’s traditions.

## Sources and editorial records

A poem still in copyright gets a reader-text guide: the student adds the poem and the guide carries no poem words. Follow [writing a reader-text guide](reader-text-guide-notes.md) as well as this standard.

Choose one reliable edition for the poem. Preserve its wording, punctuation, lineation and stanza divisions. Do not silently replace it with a different web transcription. Store edition and source information in poem metadata or accompanying editorial notes; store contextual sources in guide metadata or editorial notes. Reader-facing links belong where they contribute to the reading.

Use libraries, author archives, scholarly editions, museums, original publications and established poetry institutions. Check the actual source passage behind a factual claim. Search results help locate sources; they do not replace them. A recording or celebrity reading is not required for any guide to work.

## Files, versions and publication

First drafts and revisions intended for Studio review belong in the `bamba-content` repository at `inputs/guides/<author>--<title>/guided_plan.json` and `inputs/journeys/<journey_id>/journey.json`. Store a new cover beside its input JSON. An unchanged cover can be reused from the published export without duplicating the image. Input files must be regular files with `draft` or `in_review` status; they cannot grant approval.

Preserve guide, poem, stanza, line, chunk, session and existing page IDs. Preserve Journey IDs and poem membership unless a change of selection is intended. Start a revision from the newest published export or newer input, carrying forward human edits. Set the authored version above every known input, published version and Studio version. Never reuse a saved version number for different words or artwork. Keep `schemaVersion` unchanged for a prose revision.

Validate the inputs with `python tools/validate_inputs.py` in `bamba-content`, then commit and push them to `main`. On the authoritative Studio, Refresh fetches the latest inputs and brings new authored versions into the version history. Journey Refresh also loads their poem inputs first. Studio reports conflicting versions rather than replacing their content. Follow the existing review, independent approval and Publish workflow. Refresh is preferable to direct Import for existing guides because direct Import replaces the working copy.

Agents own `inputs/`; the production Studio owns `exports/`. Studio publishing preserves inputs and sends its validated approved export snapshot to the same repository. Local inputs can be previewed using `CONTENT_INPUTS_DIR` without enabling publishing. Do not enable laptop content sync, edit exports directly, push a competing export snapshot, or copy exports into the Flutter tree. See [content publishing](content-publishing.md).

## Before approval

Read the guide in order, including its transitions between practice and prose. Check that every observation earns its space, that factual claims have support, and that another reader has room to feel differently. Follow each neighbouring-poem link. Then validate the file and its import through the Studio, checking IDs, text, chunks and version history.

A finished guide should leave the reader closer to the poem, with enough knowledge to hear more and enough freedom to keep discovering.
