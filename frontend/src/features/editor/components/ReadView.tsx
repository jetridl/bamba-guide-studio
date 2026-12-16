import { useMemo, useRef, useState, type ReactNode } from "react"
import ReactMarkdown from "react-markdown"

import { ChipRow } from "@/components/bamba/Segmented"
import { StateDot } from "@/components/bamba/pills"
import {
  GAME_PAGE_TYPES,
  PAGE_TYPES,
  getEffectiveChunks,
  openCommentsForPage,
} from "@/features/editor/guideHelpers"
import type { SaveState } from "@/features/editor/useGuideEditor"
import type { GuideDetail, GuidePage, GuideSession, PageType, ReviewComment } from "@/lib/types"
import { cn } from "@/lib/utils"

/** "all", one page type, or every game type at once. */
type Filter = "all" | "games" | PageType

const PROSE =
  "[&_p]:mb-4 [&_p:last-child]:mb-0 [&_strong]:font-semibold [&_strong]:text-bamba-ink [&_em]:italic [&_ul]:mb-4 [&_ul]:list-disc [&_ul]:pl-5 [&_ol]:mb-4 [&_ol]:list-decimal [&_ol]:pl-5"

/** The app's own setting, so the words are judged as the reader meets them. */
const BODY_TEXT = "font-poetry text-[19px] leading-[1.65] text-bamba-muted"
const POEM_TEXT = "font-poetry text-[21px] leading-[1.65] text-bamba-ink"
const TITLE_TEXT = "font-heading text-[25px] leading-tight font-semibold text-bamba-ink"

function matches(page: GuidePage, filter: Filter): boolean {
  if (filter === "all") return true
  if (filter === "games") return GAME_PAGE_TYPES.has(page.type)
  return page.type === filter
}

/**
 * The whole guide in one column: every page as a card, in reading order, with
 * its session above it. Titles, bodies and prompts are edited here in place.
 */
export function ReadView({
  guide,
  comments,
  readOnly,
  phone,
  saving,
  onUpdate,
  onOpenPage,
  className,
}: {
  guide: GuideDetail
  comments: ReviewComment[]
  readOnly: boolean
  phone: boolean
  saving: SaveState
  onUpdate: (pageId: string, payload: Record<string, unknown>) => void
  onOpenPage: (pageId: string) => void
  className?: string
}) {
  const [filter, setFilter] = useState<Filter>("all")
  // One field at a time holds the caret, so the rest of the page stays prose.
  const [active, setActive] = useState<string | null>(null)
  const [editedPageId, setEditedPageId] = useState<string | null>(null)

  const all = useMemo(() => guide.sessions.flatMap((session) => session.pages), [guide])

  const options = useMemo(() => {
    const counts = new Map<Filter, number>()
    for (const page of all) {
      const key: Filter = GAME_PAGE_TYPES.has(page.type) ? "games" : page.type
      counts.set(key, (counts.get(key) ?? 0) + 1)
    }
    const ordered: Filter[] = PAGE_TYPES.filter((type) => !GAME_PAGE_TYPES.has(type) && counts.has(type))
    if (counts.has("games")) ordered.push("games")
    return [
      { value: "all" as Filter, label: `All ${all.length}` },
      ...ordered.map((value) => ({ value, label: `${label(value)} ${counts.get(value) ?? 0}` })),
    ]
  }, [all])

  const shown = useMemo(
    () =>
      guide.sessions
        .map((session) => ({ session, pages: session.pages.filter((page) => matches(page, filter)) }))
        .filter((group) => group.pages.length > 0),
    [filter, guide],
  )

  return (
    <div className={cn("flex flex-col", className)}>
      <div className="sticky top-0 z-10 border-b border-bamba-border bg-bamba-bg-top/95 px-5 pt-3 pb-2.5 backdrop-blur-sm md:px-6">
        <div className="mx-auto w-full max-w-[760px]">
          <ChipRow label="Filter by page type" value={filter} options={options} onChange={setFilter} />
          <p className="mt-2 text-[13px] text-bamba-muted">
            {count(shown)} of {all.length} pages
            {filter === "all" ? ` · ${guide.sessions.length} sessions` : ` · ${label(filter).toLowerCase()}`}
            {readOnly ? " · read only" : phone ? " · tap any text to edit it" : " · click any text to edit it"}
          </p>
        </div>
      </div>

      <div className="mx-auto w-full max-w-[760px] px-5 pb-24 md:px-6">
        {shown.map(({ session, pages }) => (
          <section key={session.id}>
            <div className="flex items-center gap-3 pt-6 pb-3">
              <span className="text-[11px] font-semibold tracking-[0.14em] text-bamba-accent uppercase">
                Session {session.sessionNumber} · {session.title}
              </span>
              <span className="h-px flex-grow bg-bamba-border" />
              <span className="shrink-0 text-xs text-bamba-hint">
                {filter === "all"
                  ? `${pages.length} ${pages.length === 1 ? "page" : "pages"}`
                  : `${pages.length} of ${session.pages.length}`}
              </span>
            </div>
            <div className="flex flex-col gap-4">
              {pages.map((page) => (
                <PageCard
                  key={page.id}
                  guide={guide}
                  session={session}
                  page={page}
                  comments={comments}
                  readOnly={readOnly}
                  phone={phone}
                  saving={editedPageId === page.id ? saving : null}
                  active={active}
                  onActive={setActive}
                  onUpdate={(payload) => {
                    setEditedPageId(page.id)
                    onUpdate(page.id, payload)
                  }}
                  onOpen={() => onOpenPage(page.id)}
                />
              ))}
            </div>
          </section>
        ))}

        {shown.length === 0 ? (
          <p className="mt-8 rounded-xl border border-bamba-border bg-bamba-surface p-5 text-[15px] text-bamba-muted">
            No {label(filter).toLowerCase()} pages in this guide.
          </p>
        ) : null}
      </div>
    </div>
  )
}

function count(groups: { pages: GuidePage[] }[]): number {
  return groups.reduce((total, group) => total + group.pages.length, 0)
}

function label(filter: Filter): string {
  if (filter === "all") return "All"
  if (filter === "games") return "Games"
  return filter.replace(/_/g, " ").replace(/^./, (first) => first.toUpperCase())
}

function PageCard({
  guide,
  session,
  page,
  comments,
  readOnly,
  phone,
  saving,
  active,
  onActive,
  onUpdate,
  onOpen,
}: {
  guide: GuideDetail
  session: GuideSession
  page: GuidePage
  comments: ReviewComment[]
  readOnly: boolean
  phone: boolean
  saving: SaveState | null
  active: string | null
  onActive: (key: string | null) => void
  onUpdate: (payload: Record<string, unknown>) => void
  onOpen: () => void
}) {
  const isGame = GAME_PAGE_TYPES.has(page.type)
  const isReflection = page.type === "reflection"
  const isPoem = page.type === "poem_chunk" || page.type === "whole_poem"
  const chunks = getEffectiveChunks(guide, session, page)
  const open = openCommentsForPage(comments, guide, page).filter((comment) => comment.targetId === page.externalId)
  const blocking = open.some((comment) => comment.severity === "blocking")

  return (
    <article className="rounded-xl border border-bamba-border bg-bamba-surface p-5 md:px-6">
      <div className="mb-2.5 flex items-center gap-2.5">
        <span className="inline-flex h-6 items-center rounded-full border border-bamba-warn-border bg-bamba-chip-fill px-2.5 font-mono text-[11px] text-bamba-warn-ink">
          {page.type}
        </span>
        {isPoem && chunks.length > 0 ? (
          <span className="truncate font-mono text-[11px] text-bamba-hint">
            {chunks.map((chunk) => chunk.externalId).join(" · ")}
          </span>
        ) : null}
        {open.length > 0 ? (
          <StateDot tone={blocking ? "block" : "warn"} label={blocking ? "Blocking note" : "Note"} />
        ) : null}
        <span className="ml-auto shrink-0 text-xs text-bamba-hint">
          {saving === "saving" ? (
            <span className="text-bamba-accent">Saving</span>
          ) : saving === "error" ? (
            <span className="font-semibold text-bamba-block-ink">Save failed</span>
          ) : (
            `page ${page.orderIndex + 1}`
          )}
        </span>
        <button type="button" onClick={onOpen} className="shrink-0 text-[13px] text-bamba-accent hover:underline">
          Open
        </button>
      </div>

      <Editable
        id={`${page.id}:title`}
        value={page.title ?? ""}
        placeholder="Untitled page"
        label={`Title of page ${page.orderIndex + 1}`}
        singleLine
        readOnly={readOnly}
        active={active}
        onActive={onActive}
        onChange={(title) => onUpdate({ title })}
        textClass={TITLE_TEXT}
        className="mb-2"
      />

      {isPoem ? (
        <>
          <div className={cn(POEM_TEXT, "flex flex-col gap-3")}>
            {chunks.length > 0 ? (
              chunks.map((chunk) => (
                <p key={chunk.id} className="whitespace-pre-wrap">
                  {chunk.text || "The private poem text has not been added yet."}
                </p>
              ))
            ) : page.type === "whole_poem" ? (
              <p className="whitespace-pre-wrap">{guide.poem.text || "The private poem text has not been added yet."}</p>
            ) : (
              <p className="text-[15px] text-bamba-hint">No lines linked to this page yet.</p>
            )}
          </div>
          <p className="mt-3 text-xs text-bamba-hint">
            The poem's own lines, so they stay as they are here. The title above is yours to change.
          </p>
        </>
      ) : null}

      {isReflection ? (
        <Editable
          id={`${page.id}:prompt`}
          value={page.prompt ?? ""}
          placeholder="Write the prompt"
          label={`Prompt of page ${page.orderIndex + 1}`}
          readOnly={readOnly}
          active={active}
          onActive={onActive}
          onChange={(prompt) => onUpdate({ prompt })}
          textClass={POEM_TEXT}
        />
      ) : null}

      {isGame ? (
        <GameLines guide={guide} session={session} page={page} />
      ) : null}

      {!isPoem && !isReflection && !isGame ? (
        <Editable
          id={`${page.id}:body`}
          value={page.bodyMarkdown ?? ""}
          placeholder="Write the body"
          label={`Body of page ${page.orderIndex + 1}`}
          readOnly={readOnly}
          active={active}
          onActive={onActive}
          onChange={(bodyMarkdown) => onUpdate({ bodyMarkdown })}
          textClass={cn(BODY_TEXT, PROSE)}
          markdown
        />
      ) : null}

      {phone && active?.startsWith(page.id) ? (
        <p className="mt-3 text-xs text-bamba-hint">Markdown, as in the page editor. It saves as you pause.</p>
      ) : null}
    </article>
  )
}

/** What the reader will be asked to supply, so a game can be judged at a glance. */
function GameLines({ guide, session, page }: { guide: GuideDetail; session: GuideSession; page: GuidePage }) {
  const chunks = getEffectiveChunks(guide, session, page)
  if (chunks.length === 0) {
    return <p className="text-[15px] text-bamba-hint">No lines linked to this game yet.</p>
  }
  return (
    <div className="flex flex-col gap-2">
      {chunks.map((chunk) => (
        <p key={chunk.id} className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
          {(chunk.text || "").split(/\s+/).filter(Boolean).map((word, index) => {
            const hidden = page.type === "full_chunk_typing_game" || index % 3 === 1
            return hidden ? (
              <span
                key={`${word}-${index}`}
                className="inline-flex h-7 min-w-14 items-center justify-center rounded-md bg-bamba-chip-fill px-2.5 font-mono text-xs text-bamba-warn-ink"
              >
                ____
              </span>
            ) : (
              <span key={`${word}-${index}`} className="font-poetry text-lg">
                {word}
              </span>
            )
          })}
        </p>
      ))}
      <p className="mt-1 text-xs text-bamba-hint">The blanks are what the reader fills in. Edit the words in Pages.</p>
    </div>
  )
}

/**
 * Prose until you want it otherwise. The resting block and the field share one
 * set of type styles, and the field's padding is cancelled by an equal negative
 * margin, so no word moves when the caret arrives.
 */
function Editable({
  id,
  value,
  placeholder,
  label,
  readOnly,
  active,
  onActive,
  onChange,
  textClass,
  className,
  markdown = false,
  singleLine = false,
}: {
  id: string
  value: string
  placeholder: string
  label: string
  readOnly: boolean
  active: string | null
  onActive: (key: string | null) => void
  onChange: (value: string) => void
  textClass: string
  className?: string
  markdown?: boolean
  singleLine?: boolean
}) {
  const ref = useRef<HTMLTextAreaElement | HTMLInputElement | null>(null)
  const editing = active === id

  if (readOnly) {
    return (
      <div className={cn(textClass, className)}>{body(value, placeholder, markdown)}</div>
    )
  }

  if (editing) {
    const shared = cn(
      textClass,
      "-mx-2.5 block w-[calc(100%+1.25rem)] rounded-xl border border-bamba-accent bg-bamba-bg-top px-2.5 py-1.5 outline-none ring-3 ring-ring/25",
      className,
    )
    return singleLine ? (
      <input
        ref={ref as React.Ref<HTMLInputElement>}
        aria-label={label}
        autoFocus
        className={shared}
        placeholder={placeholder}
        value={value}
        onBlur={() => onActive(null)}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => event.key === "Escape" && onActive(null)}
      />
    ) : (
      <textarea
        ref={ref as React.Ref<HTMLTextAreaElement>}
        aria-label={label}
        autoFocus
        rows={Math.max(3, value.split("\n").length)}
        className={cn(shared, "field-sizing-content resize-none")}
        placeholder={placeholder}
        value={value}
        onBlur={() => onActive(null)}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={(event) => event.key === "Escape" && onActive(null)}
      />
    )
  }

  return (
    <div
      role="button"
      tabIndex={0}
      aria-label={`${label}. Activate to edit.`}
      className={cn(
        textClass,
        "-mx-2.5 cursor-text rounded-xl border border-transparent px-2.5 py-1.5 transition hover:bg-bamba-chip-fill focus-visible:bg-bamba-chip-fill focus-visible:outline-none",
        className,
      )}
      onClick={() => onActive(id)}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault()
          onActive(id)
        }
      }}
    >
      {body(value, placeholder, markdown)}
    </div>
  )
}

function body(value: string, placeholder: string, markdown: boolean): ReactNode {
  if (!value.trim()) return <span className="text-bamba-hint italic">{placeholder}</span>
  if (markdown) return <ReactMarkdown>{value}</ReactMarkdown>
  return <span className="whitespace-pre-wrap">{value}</span>
}
