import { useEffect, useState } from "react"
import { Lock } from "lucide-react"

import { Banner } from "@/components/bamba/Banner"
import { ActionButton } from "@/components/bamba/Button"
import { Field, inputClass, textareaClass } from "@/components/bamba/Field"
import { Segmented } from "@/components/bamba/Segmented"
import { Sheet } from "@/components/bamba/Sheet"
import type { GuideDetail, ReaderTextUpdate, TextSource } from "@/lib/types"

/**
 * Where the poem's words come from. A bundled guide ships them; a reader-text
 * guide ships only a fingerprint, and the student adds the poem in the app.
 * The edition text stays in the Studio: it checks the guide, it never ships.
 */
export function ReaderTextSheet({
  open,
  onOpenChange,
  guide,
  readOnly,
  onSave,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  guide: GuideDetail
  readOnly: boolean
  onSave: (payload: ReaderTextUpdate) => Promise<string | null>
}) {
  const poem = guide.poem
  const [source, setSource] = useState<TextSource>(poem.textSource)
  const [editionName, setEditionName] = useState(poem.editionName ?? "")
  const [editionText, setEditionText] = useState(poem.editionText ?? "")
  const [linkUrl, setLinkUrl] = useState(poem.sourceLink?.url ?? "")
  const [linkLabel, setLinkLabel] = useState(poem.sourceLink?.label ?? "")
  const [rebuild, setRebuild] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setSource(poem.textSource)
    setEditionName(poem.editionName ?? "")
    setEditionText(poem.editionText ?? "")
    setLinkUrl(poem.sourceLink?.url ?? "")
    setLinkLabel(poem.sourceLink?.label ?? "")
    setRebuild(false)
    setError(null)
  }, [open, poem])

  async function save() {
    setSaving(true)
    setError(null)
    const payload: ReaderTextUpdate =
      source === "bundled"
        ? { textSource: "bundled" }
        : {
            textSource: "reader",
            editionName,
            sourceLink: linkUrl.trim() ? { url: linkUrl.trim(), label: linkLabel.trim() } : null,
            ...(editionText !== (poem.editionText ?? "") || rebuild ? { editionText, rebuildFingerprint: rebuild } : {}),
          }
    const problem = await onSave(payload)
    setSaving(false)
    if (problem) setError(problem)
    else onOpenChange(false)
  }

  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title="Poem text"
      description="Bundled guides carry the poem. For a poem still in copyright, the student adds the text in the app."
    >
      <div className="flex flex-col gap-5">
        <Segmented
          label="Text source"
          value={source}
          onChange={setSource}
          options={[
            { value: "bundled", label: "Bundled" },
            { value: "reader", label: "Reader adds it" },
          ]}
        />
        {source === "reader" ? (
          <>
            <Field label="Edition" hint="The book students hold, shown in the app as the source.">
              <input
                className={inputClass}
                value={editionName}
                disabled={readOnly}
                placeholder="Prescribed poetry anthology, 2026–2028"
                onChange={(event) => setEditionName(event.target.value)}
              />
            </Field>
            <Field
              label="Edition text · private"
              hint={
                <span className="inline-flex items-start gap-1.5">
                  <Lock className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                  Stays in the Studio. It checks the fingerprint and quotations and fills the preview; it is never
                  exported or published. One poem line per line, a blank line between stanzas, “## ” before a stanza
                  title.
                </span>
              }
            >
              <textarea
                className={textareaClass}
                rows={10}
                value={editionText}
                disabled={readOnly}
                spellCheck={false}
                placeholder={poem.hasFingerprint ? "Edition text needed" : "Paste the poem as students hold it"}
                onChange={(event) => setEditionText(event.target.value)}
              />
            </Field>
            {poem.hasFingerprint ? (
              <label className="flex items-start gap-3 text-sm leading-snug text-bamba-muted">
                <input
                  type="checkbox"
                  className="mt-0.5 size-4 accent-bamba-accent"
                  checked={rebuild}
                  disabled={readOnly}
                  onChange={(event) => setRebuild(event.target.checked)}
                />
                Rebuild the fingerprint from this edition. Only when the guide should follow a corrected edition.
              </label>
            ) : null}
            <Field label="Source link" hint="Optional. A direct https poem page or PDF from a supported poetry library or education source. Its poem text must match this edition word for word.">
              <input
                className={inputClass}
                value={linkUrl}
                disabled={readOnly}
                inputMode="url"
                placeholder="https://www.poetryfoundation.org/poems/…"
                onChange={(event) => setLinkUrl(event.target.value)}
              />
            </Field>
            {linkUrl.trim() ? (
              <Field label="Link label">
                <input
                  className={inputClass}
                  value={linkLabel}
                  disabled={readOnly}
                  placeholder="Poetry Foundation"
                  onChange={(event) => setLinkLabel(event.target.value)}
                />
              </Field>
            ) : null}
          </>
        ) : null}
        {error ? (
          <Banner tone="warn" role="alert">
            {error}
          </Banner>
        ) : null}
        <div className="flex gap-3">
          <ActionButton className="flex-1" onClick={() => onOpenChange(false)}>
            Cancel
          </ActionButton>
          <ActionButton variant="primary" className="flex-1" disabled={readOnly || saving} onClick={() => void save()}>
            {saving ? "Saving…" : "Save"}
          </ActionButton>
        </div>
      </div>
    </Sheet>
  )
}
