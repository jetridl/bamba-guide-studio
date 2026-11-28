import { useEffect, useMemo, useState } from "react"
import { Link } from "react-router"

import { PageTitle, StudioShell } from "@/components/StudioShell"
import { Banner } from "@/components/bamba/Banner"
import { Bone } from "@/components/bamba/Bone"
import { ChipRow } from "@/components/bamba/Segmented"
import { ListSurface } from "@/components/bamba/Surface"
import { api } from "@/lib/api"
import type { ActivityEntry } from "@/lib/types"

const VERBS: Record<string, string> = {
  created: "started",
  edited: "edited",
  imported: "imported",
  imported_review: "imported a review of",
  marked_in_review: "handed over",
  approved: "approved",
  published: "published",
  downloaded: "downloaded",
  deleted: "deleted",
  saved_version: "saved a version of",
  restored_version: "brought back an older version of",
  refreshed: "refreshed",
  added_note: "left a note on",
  resolved_note: "resolved a note on",
  dismissed_note: "dismissed a note on",
  accepted_note: "accepted a suggestion on",
  reopened_note: "reopened a note on",
  added_user: "added",
  changed_user: "changed",
}

// Words that follow the item's name: "Ana handed over The Tyger for review".
const AFTER: Record<string, string> = { marked_in_review: " for review" }

type Filter = "all" | "guide" | "journey" | "user"

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "guide", label: "Guides" },
  { value: "journey", label: "Journeys" },
  { value: "user", label: "People" },
]

function objectLink(entry: ActivityEntry): string | null {
  if (!entry.objectId || entry.action === "deleted") return null
  if (entry.objectType === "guide") return `/guides/${entry.objectId}`
  if (entry.objectType === "journey") return `/journeys/${entry.objectId}`
  return null
}

function extra(entry: ActivityEntry): string | null {
  const detail = entry.detail
  if (typeof detail.version === "number" && entry.objectType !== "user") return `version ${detail.version}`
  if (entry.objectType === "user" && typeof detail.role === "string") return `as ${detail.role}`
  if (entry.objectType === "user" && Array.isArray(detail.role)) return `role ${detail.role[0] ?? "none"} → ${detail.role[1]}`
  if (entry.objectType === "user" && Array.isArray(detail.active)) return detail.active[1] ? "switched on" : "switched off"
  return null
}

function day(value: string | null) {
  if (!value) return "Earlier"
  const date = new Date(value)
  const today = new Date()
  const yesterday = new Date(today)
  yesterday.setDate(today.getDate() - 1)
  if (date.toDateString() === today.toDateString()) return "Today"
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday"
  return date.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" })
}

function time(value: string | null) {
  return value ? new Date(value).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" }) : ""
}

/** Who did what, and when: newest first, one line each, grouped by day. */
export function ActivityPage() {
  const [entries, setEntries] = useState<ActivityEntry[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<Filter>("all")

  useEffect(() => {
    api
      .activity({ objectType: filter === "all" ? undefined : filter, limit: 300 })
      .then(setEntries)
      .catch((caught: unknown) => setError(caught instanceof Error ? caught.message : "Could not load the activity."))
  }, [filter])

  const days = useMemo(() => {
    const groups: { label: string; entries: ActivityEntry[] }[] = []
    for (const entry of entries ?? []) {
      const label = day(entry.at)
      const last = groups[groups.length - 1]
      if (last && last.label === label) last.entries.push(entry)
      else groups.push({ label, entries: [entry] })
    }
    return groups
  }, [entries])

  return (
    <StudioShell>
      <PageTitle title="Activity" subtitle="Who wrote, reviewed, approved and published what, and when." />
      <ChipRow label="Filter activity" value={filter} options={FILTERS} onChange={setFilter} className="mb-5" />
      {error ? (
        <Banner tone="warn" role="alert">
          {error}
        </Banner>
      ) : null}
      {entries === null && !error ? (
        <div role="status" aria-busy="true" className="flex flex-col gap-3">
          {[0, 1, 2, 3].map((index) => (
            <Bone key={index} className="h-14 w-full" />
          ))}
        </div>
      ) : null}
      {entries !== null && entries.length === 0 ? (
        <p className="rounded-xl border border-bamba-border bg-bamba-surface p-5 text-sm text-bamba-muted">
          Nothing has happened here yet.
        </p>
      ) : null}
      <div className="flex flex-col gap-6">
        {days.map((group) => (
          <section key={group.label}>
            <h2 className="mb-2 px-1 text-[11px] font-semibold tracking-[0.14em] text-bamba-muted uppercase">
              {group.label}
            </h2>
            <ListSurface>
              {group.entries.map((entry) => {
                const link = objectLink(entry)
                const note = typeof entry.detail.note === "string" ? entry.detail.note : null
                const more = extra(entry)
                return (
                  <div key={entry.id} className="flex gap-4 px-4 py-3.5">
                    <span className="w-16 shrink-0 pt-0.5 text-[13px] whitespace-nowrap text-bamba-hint tabular-nums">{time(entry.at)}</span>
                    <span className="min-w-0 flex-1 text-[15px] leading-relaxed">
                      <span className="font-semibold">{entry.actorName}</span>{" "}
                      {VERBS[entry.action] ?? entry.action.replaceAll("_", " ")}{" "}
                      {link ? (
                        <Link to={link} className="font-heading text-[17px] text-bamba-ink">
                          {entry.objectLabel}
                        </Link>
                      ) : (
                        <span className="font-heading text-[17px]">{entry.objectLabel}</span>
                      )}
                      {AFTER[entry.action] ?? ""}
                      {more ? <span className="text-bamba-muted"> · {more}</span> : null}
                      {note ? (
                        <span className="mt-1 block truncate text-[13px] text-bamba-hint">“{note}”</span>
                      ) : null}
                    </span>
                  </div>
                )
              })}
            </ListSurface>
          </section>
        ))}
      </div>
    </StudioShell>
  )
}
