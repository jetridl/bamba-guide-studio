import { useEffect, useState } from "react"
import ReactMarkdown from "react-markdown"

import { GAME_PAGE_TYPES, getEffectiveChunks, getGameLineOptions, getPageLineSelection } from "@/features/editor/guideHelpers"
import { api } from "@/lib/api"
import type { GuideDetail, GuidePage, GuideSession } from "@/lib/types"
import { cn } from "@/lib/utils"

// Taken from the app's own study screen: poem reading 21/1.65, prose 19/1.65,
// headings 26/600, all in EB Garamond, under an amber eyebrow.
const POEM = "font-poetry text-[21px] leading-[1.65] text-bamba-ink"
const PROSE =
  "font-poetry text-[19px] leading-[1.65] text-bamba-muted [&_p]:mb-4 [&_p:last-child]:mb-0 [&_strong]:font-semibold [&_strong]:text-bamba-ink [&_em]:italic [&_h1]:mb-3 [&_h1]:text-[22px] [&_h1]:font-semibold [&_h1]:text-bamba-ink [&_h2]:mb-2 [&_h2]:text-[20px] [&_h2]:font-semibold [&_h2]:text-bamba-ink [&_ul]:mb-4 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:mb-4 [&_ol]:list-decimal [&_ol]:pl-5"

/**
 * Fill {{line:…}}, {{poem}} and the other placeholders the way the app will.
 * The Studio renders them from the poem it holds (for a reader-text poem, the
 * private edition), so the words never live in the browser beyond the preview.
 */
function useRenderedTexts(guideId: string, texts: (string | null | undefined)[]): (string | null | undefined)[] {
  const key = JSON.stringify(texts)
  const [rendered, setRendered] = useState<{ key: string; texts: (string | null)[] } | null>(null)

  useEffect(() => {
    const wanted = JSON.parse(key) as (string | null)[]
    if (!wanted.some((text) => text?.includes("{{"))) return
    const timer = window.setTimeout(() => {
      api
        .renderPlaceholders(guideId, wanted)
        .then((result) => setRendered({ key, texts: result.texts }))
        .catch(() => undefined)
    }, 300)
    return () => window.clearTimeout(timer)
  }, [guideId, key])

  return rendered?.key === key ? rendered.texts : texts
}

/**
 * The page as the app shows it. On a phone this fills the screen;
 * on a laptop it sits in a phone frame beside the editor.
 */
export function PagePreview({
  guide,
  session,
  page,
  className,
}: {
  guide: GuideDetail
  session: GuideSession | null
  page: GuidePage | null
  className?: string
}) {
  const linkedChunks = page && session ? getEffectiveChunks(guide, session, page) : []
  const [sessionTitle, rawTitle, rawBody, rawPrompt] = useRenderedTexts(guide.id, [
    session?.title ?? null,
    page?.title ?? null,
    page?.bodyMarkdown ?? null,
    page?.prompt ?? null,
  ])
  const shown = page ? { ...page, title: rawTitle, bodyMarkdown: rawBody, prompt: rawPrompt } : null
  const [gamePosition, setGamePosition] = useState({ pageId: "", index: 0 })
  const selectedLineIds = page ? getPageLineSelection(page) : null
  const lineOptions = page && session ? getGameLineOptions(guide, session, page) : []
  const gameLines = selectedLineIds
    ? selectedLineIds.map((id) => lineOptions.find((line) => line.id === id)?.text ?? "").filter((line) => line.trim())
    : linkedChunks.flatMap((chunk) => chunk.text.split(/\r?\n/).filter((line) => line.trim()))
  const promptSize = guide.metadata.learningChunkPerSession === true ? 2 : Math.max(1, gameLines.length)
  const promptCount = Math.ceil(gameLines.length / promptSize)
  const promptIndex = Math.min(gamePosition.pageId === page?.id ? gamePosition.index : 0, Math.max(0, promptCount - 1))
  const promptLines = gameLines.slice(promptIndex * promptSize, (promptIndex + 1) * promptSize)

  return (
    <article className={cn("flex min-h-0 flex-col px-6 py-7", className)}>
      <p className="mb-2.5 text-[11px] font-semibold tracking-[0.14em] text-bamba-accent uppercase">
        {sessionTitle ?? guide.title}
      </p>
      <h1 className="mb-5 font-heading text-[26px] leading-[1.25] font-semibold">
        {shown?.title || page?.type || guide.title}
      </h1>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {!page ? (
          <p className="text-[15px] text-bamba-muted">Choose a page to see it here.</p>
        ) : GAME_PAGE_TYPES.has(page.type) ? (
          <div className="flex flex-col gap-3">
            {promptCount > 1 ? (
              <nav aria-label="Game prompts" className="flex items-center justify-between gap-2 text-sm text-bamba-muted">
                <button type="button" disabled={promptIndex === 0} className="disabled:opacity-40"
                  onClick={() => setGamePosition({ pageId: page.id, index: promptIndex - 1 })}>Previous</button>
                <span>Prompt {promptIndex + 1} of {promptCount}</span>
                <button type="button" disabled={promptIndex + 1 === promptCount} className="disabled:opacity-40"
                  onClick={() => setGamePosition({ pageId: page.id, index: promptIndex + 1 })}>Next</button>
              </nav>
            ) : null}
            {promptLines.map((line, lineIndex) => (
              <div key={lineIndex} className="rounded-xl border border-bamba-border bg-bamba-quiet-surface p-3">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-2">
                  {line.split(/\s+/).map((word, index) => {
                    const hidden = page.type === "full_chunk_typing_game" || index % 3 === 1
                    return (
                      <span
                        key={`${word}-${index}`}
                        className={
                          hidden
                            ? "inline-flex h-8 min-w-16 shrink-0 items-center justify-center rounded-md bg-bamba-chip-fill px-3 font-mono text-sm"
                            : "font-poetry text-lg leading-8"
                        }
                      >
                        {hidden ? "____" : word}
                      </span>
                    )
                  })}
                </div>
              </div>
            ))}
            {shown?.bodyMarkdown ? (
              <div className={cn(PROSE, "mt-2 text-[15px] leading-[1.6]")}>
                <ReactMarkdown>{shown.bodyMarkdown}</ReactMarkdown>
              </div>
            ) : null}
          </div>
        ) : page.type === "poem_chunk" && page.bodyMarkdown?.trim() === "{{poem}}" ? (
          // The whole-poem reading page: its body is {{poem}}.
          <div className={cn(POEM, "whitespace-pre-wrap")}>{shown?.bodyMarkdown}</div>
        ) : page.type === "poem_chunk" ? (
          <div className={cn(POEM, "flex flex-col gap-4")}>
            {linkedChunks.map((chunk) => (
              <p key={chunk.id} className="whitespace-pre-wrap">
                {chunk.text}
              </p>
            ))}
          </div>
        ) : page.type === "recap_previous" ? (
          <div className="flex flex-col gap-5">
            {linkedChunks.length > 0 ? (
              <div className={cn(POEM, "flex flex-col gap-3")}>
                {linkedChunks.map((chunk) => (
                  <p key={chunk.id} className="whitespace-pre-wrap">
                    {chunk.text}
                  </p>
                ))}
              </div>
            ) : null}
            <div className={PROSE}>
              <ReactMarkdown>{shown?.bodyMarkdown ?? ""}</ReactMarkdown>
            </div>
          </div>
        ) : page.type === "whole_poem" ? (
          <div className={cn(POEM, "whitespace-pre-wrap")}>{guide.poem.text}</div>
        ) : page.type === "reflection" ? (
          <p className={POEM}>{shown?.prompt}</p>
        ) : (
          <div className={PROSE}>
            <ReactMarkdown>{shown?.bodyMarkdown ?? ""}</ReactMarkdown>
          </div>
        )}
      </div>
    </article>
  )
}
