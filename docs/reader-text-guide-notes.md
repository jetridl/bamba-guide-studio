<!-- Copied from the bamba repository, docs/studio/reader-text-guide-notes.md. Keep the two in step. -->

# Writing a reader-text guide

For agents and editors drafting a guide for a poem that is **still in
copyright**. The student adds the poem from their own anthology; the guide
must work without containing it. Everything in Bamba Guide Studio's
[guide authoring standard](guide-authoring-standard.md)
still applies: the voice, the continuous reading, verified facts, calm
practice instructions. This document adds what changes when you cannot quote.

Product and format: `reader-text-spec.md` in the bamba repository.
Checks that block export: [reader-text guides in the README](../README.md#reader-text-guides)
(from bamba's `docs/studio/copyright-validation.md`).

## When a guide is reader-text

Use a reader-text guide unless the poem is out of copyright **in every
country the app is released in**. South Africa protects works for the
author's life plus 50 years; the EU and UK for life plus 70; the US has its
own publication-date rules. When in doubt, reader-text. Also check that the
edition itself is free: a modern scholarly edition of an old poem can carry
its own copyright.

## The rules

1. **No poem text in the guide.** Never write `poem.text` or `lines[].text`.
   The tool writes the shape (`wordCount`) and fingerprint for you.
2. **No quotation of four or more consecutive words**, anywhere a reader or
   the bundle can see: titles, bodies, prompts, focus summaries, chunk
   labels, stanza titles, cover alt text, metadata. Studio blocks it.
3. **Quote through placeholders.** When the reading needs the poem's own
   words, use `{{line:ID}}`, `{{lines:FROM..TO}}` or `{{words:ID:3-5}}`. The
   app fills them from the student's text.
4. **Up to three words may be quoted directly**, a single image or word you
   are discussing, but do not chain short quotes until they rebuild a line,
   and prefer `{{words:…}}` for any exact phrase.
5. **No keys to the poem.** No first letters, no word lists, no "missing
   words" content, no paraphrase that follows the poem line by line closely
   enough to stand in for it. The app generates every game from the
   student's text.
6. **Titles in your own words.** Session and page titles may not borrow the
   poem's phrases. *The Forests of the Night* becomes *A Fire in the Dark*.
7. **Chunk labels by position:** *Lines 1–4*, *Stanza 2*, *The last six
   lines*.
8. **Whole-poem pages** have the body `{{poem}}` and nothing else.
9. **Journey text** (introductions, notes, closings) may not quote a
   reader-text poem at all, and placeholders are not available there.
10. **The edition text never enters Git.** Not `bamba-content`, not the
    public `bamba-guide-studio` repository, not an issue or pull request.
    Keep it in a private folder outside every repository, and in Studio's
    private edition field.

## Placeholders

| You write | The student sees |
| --- | --- |
| `{{poem}}` | the whole poem, with stanza breaks (whole-poem pages only) |
| `{{line:stanza_2_line_3}}` | that line |
| `{{lines:stanza_2_line_1..stanza_2_line_4}}` | those lines, one per line |
| `{{words:stanza_2_line_3:4}}` | the 4th word of that line |
| `{{words:stanza_2_line_3:4-6}}` | words 4 to 6, without the punctuation around them |

Words are counted as Bamba counts them: numerals are skipped, *self-same*
is one word, *’T is* is two. `preview` shows exactly what you will get, so
check every `{{words:…}}` there.

Placeholders work in page titles, page bodies and prompts, and in session
titles, subtitles and focus summaries. Use them sparingly in titles.

## Writing without quoting

The best notes rarely needed long quotations anyway. Ways to stay near the
words:

- **Point, then let the student look.** *Read line 7 again and listen to
  where the stress falls.* The line is on the facing practice page.
- **Quote by placeholder, then discuss.** `{{line:stanza_1_line_1}}` on its
  own line, then your observation.
- **Name one word.** *The verb is {{words:stanza_1_line_1:5}}, and it carries
  the whole engine.* Or plainly: *the verb "coughs"*.
- **Describe sound and shape** rather than reproducing them: *three hard
  consonants in four syllables*, *the line runs on into the next stanza
  without a pause*, *the only line without a comma*.
- **Count and locate:** *the question the poem asks three times*, *the second
  half of line 12*.

Avoid long paraphrase. A paraphrase that tracks every line is a substitute
for the poem and is no kinder to its author than a quotation.

## Page templates

Lengths follow the authoring standard: 30–70 words for an observation, 120 at
most for a commentary page. Practice instructions stay short and functional.

### Whole poem (`poem_chunk`, `metadata.scope: "whole_poem"`)

```json
{ "type": "poem_chunk", "title": "The Whole Poem", "bodyMarkdown": "{{poem}}",
  "chunkIds": [], "metadata": { "scope": "whole_poem" } }
```

### Today's lines (`poem_chunk`, read-through)

```json
{ "type": "poem_chunk", "title": "Today's Lines",
  "bodyMarkdown": "Read today's lines once or twice.",
  "chunkIds": ["chunk_2"], "roundType": "readThrough" }
```

The app shows the chunk's lines from the student's text below the body. Do
not paste them into the body.

### Intro (`intro`, first session)

Open inside the poem: its situation, its first sound or image, in your own
words. One placeholder at most.

> *Template:* `[What the poem first puts in front of us, described.]`
> `{{line:FIRST_LINE}}` `[One observation about it.] [Where today's lines go.]`

### Poet background (`poet_background`)

Verified facts that change the reading: where and when the poet lived and
wrote, a relevant concern or form. Quote other writers only briefly and with
attribution; their words may be in copyright too. No quotation of the poem.

### Context or poem background (`context`, `poem_background`)

First publication and collection (distinguish composition, publication and
revision), the occasion if verified, the historical setting that changes how
the poem sounds. For prescribed texts, avoid exam-answer phrasing; offer a
reading, not a mark scheme.

### Commentary (`commentary`)

The heart of the guide. Follow the poem's own development. Typical shape:

> *Template:* `{{lines:A..B}}` *or* `{{line:A}}`
> `[What changes here, with evidence from one word or sound: {{words:A:n}}.]`
> `[What that does to the reading, held open rather than settled.]`

### Reflection (`reflection`, in `prompt`)

One open question, about something in the language. May point to a line:
*What changes for you between line 4 and line 9?* Never ask for personal
disclosure.

### Recap and completion (`recap`, `completion`)

Carry one image or question forward, in your own words. A placeholder for
the image is fine; a summary of the poem is not.

### Games (`first_word_game`, `first_letter_game`, `last_word_game`, `first_last_word_game`, `hidden_word_game`)

Instruction only, as today: *Only the first letter of each word is shown.
Recall the full lines.* The app builds the game from the student's text.

## Skeleton

`reader_guide.py init` writes this shape (no poem text) for you:

```jsonc
{
  "schemaVersion": 3,
  "guide": { "id": "POEM_guide_v1", "poemId": "POEM", "title": "TITLE Guided Plan",
             "version": 1, "status": "draft", "description": "", "metadata": {} },
  "poem": { "id": "POEM", "title": "TITLE", "author": "AUTHOR", "year": null,
            "textSource": "reader", "metadata": {},
            "readerText": { "edition": "IEB Grade 12 English HL prescribed poetry anthology 2026–2028",
                            "algorithm": "bamba-words-v1", "wordCount": 0, "sha256": "…", "hints": [] } },
  "stanzas": [ { "id": "stanza_1", "orderIndex": 0, "title": null } ],
  "lines":   [ { "id": "stanza_1_line_1", "stanzaId": "stanza_1", "orderIndex": 0,
                 "stanzaOrderIndex": 0, "wordCount": 7 } ],
  "chunks":  [ { "id": "chunk_1", "orderIndex": 0, "lineIds": ["stanza_1_line_1"], "label": "Lines 1–4" } ],
  "sessions": [ { "id": "POEM_day_1", "sessionNumber": 1, "title": "IN YOUR OWN WORDS",
                  "subtitle": "Day 1", "focusSummary": "", "orderIndex": 0,
                  "pages": [ { "type": "poem_chunk", "bodyMarkdown": "{{poem}}",
                               "metadata": { "scope": "whole_poem" } } ] } ]
}
```

Section numerals and headings that the anthology prints (*I*, *II*) are
stanza titles (`## I` in the edition file), not lines.

## The edition file

The editor's private copy of the poem, as plain text. The tool reads it and
never writes it anywhere.

- **The poem's lines only**, exactly as the anthology prints them: words,
  punctuation, capitals, line breaks.
- **No title, poet, source, page header or line numbers.** The title and poet
  go to `init` (`--title`, `--author`) and live in the guide. A heading left
  in the file would be fingerprinted as line 1 and no reader's text would
  match: the tool refuses a file that starts with the poet's name and warns
  when the first line equals the title (a poem titled by its first line is
  fine).
- **A blank line between stanzas.** Printed section titles (*I*, *II*) go on
  their own line as `## I`.
- **UTF-8, anywhere outside a repository**, for example
  `~/bamba-editions/<poem-id>.txt`. In a cloud session, give the agent the
  text in the conversation and have it write the file to its scratch folder,
  never into a checkout.

```text
## I
First line of the first stanza,
second line,

first line of the next stanza
```

## Workflow

The tool is `reader_guide.py`: `tools/reader_text/` in `bamba-content`, where
guides are written (`tool/reader_text/` in the bamba repository).

1. **Get the edition legitimately**: the anthology students use, from the
   school or publisher. Not a file-sharing upload.
2. **Write the edition file** as above. Read it against the book twice.
3. **Create the guide:** `python3 -I tools/reader_text/reader_guide.py init
   EDITION -o inputs/guides/<author>--<title>/guided_plan.json --poem-id …
   --title … --author … --edition "…"`. It writes stanzas, lines, chunks per
   stanza, word counts and the fingerprint, and no text.
   **Converting an existing guide** (a bundled poem found to be in
   copyright): keep its file and every ID, add `poem.readerText.edition`,
   raise `guide.version`, build the edition file from the exact text the guide
   held, and run `refresh`. Readers who already hold that text keep their
   progress and are not asked for it again; the old words then come out of
   the guide (whole-poem pages become `{{poem}}`) and `check` finds the
   quotations to rewrite.
4. **Shape passages and sessions** as for any guide. If you change lines,
   keep existing IDs and run `refresh`.
5. **Write the notes** with the templates above.
6. **Check until clean:** `reader_guide.py check EDITION guided_plan.json`.
   Fix every blocking issue; do not work around the scanner with spelling
   tricks. `python tools/validate_inputs.py` must pass too.
7. **Read it through** with `preview`, as a student would, placeholders
   filled. Every `{{words:…}}` must land on the word you meant.
8. **Optional source link:** only for a page whose text is word for word the
   edition. Copy the page's text into a private file and run `reader_guide.py
   match EDITION guided_plan.json PAGE.txt`; it must say `matched`. Record the
   check in your editorial notes, not the text.
9. **Commit only the guide JSON** to `bamba-content/inputs/guides/…`.
   `git diff` must show no poem text; `grep '"text"'` on the file must find
   nothing.
10. **In Studio**, after Refresh, paste the same edition text into the poem's
    private *Poem text* sheet. Studio recomputes the fingerprint (it must
    equal the guide's), runs the same checks, and blocks approval until they
    pass.

## Before you hand it over

- [ ] `check` reports no blocking issues.
- [ ] No title borrows the poem's phrasing.
- [ ] Whole-poem pages are exactly `{{poem}}`.
- [ ] Chunk labels name positions, not words.
- [ ] Every placeholder renders the intended words in `preview`.
- [ ] No paraphrase walks through the poem line by line.
- [ ] Facts are sourced in editorial notes; other writers are quoted briefly.
- [ ] The edition file is outside every repository; the committed JSON has no
      poem text.
