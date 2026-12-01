import { useEffect, useMemo, useState } from "react"
import { Link } from "react-router"
import { FileJson, MoreHorizontal, Plus, RefreshCw } from "lucide-react"

import { PageTitle, StudioShell } from "@/components/StudioShell"
import { ActionList } from "@/components/bamba/ActionList"
import { Bone } from "@/components/bamba/Bone"
import { Banner } from "@/components/bamba/Banner"
import { ActionButton, IconButton } from "@/components/bamba/Button"
import { ChipRow } from "@/components/bamba/Segmented"
import { Sheet } from "@/components/bamba/Sheet"
import { ListRow, ListSurface } from "@/components/bamba/Surface"
import { GuideStatusPill, Pill, StateDot, statusLabel, statusTone } from "@/components/bamba/pills"
import { api } from "@/lib/api"
import { useAuth } from "@/lib/auth"
import type { GuideStatus, GuideSummary } from "@/lib/types"

type Filter = "all" | GuideStatus

const FILTERS: { value: Filter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "in_review", label: "In review" },
  { value: "approved", label: "Approved" },
  { value: "draft", label: "Draft" },
  { value: "exported", label: "Exported" },
]

export function GuideListPage() {
  const [guides, setGuides] = useState<GuideSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const { canPublish } = useAuth()
  const [refreshing, setRefreshing] = useState(false)
  const [notice, setNotice] = useState<string | null>(null)
  const [filter, setFilter] = useState<Filter>("all")
  const [menuOpen, setMenuOpen] = useState(false)

  async function load(clearError = true) {
    setLoading(true)
    if (clearError) setError(null)
    try {
      setGuides(await api.listGuides())
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load guides.")
    } finally {
      setLoading(false)
    }
  }

  async function refresh() {
    setMenuOpen(false)
    setRefreshing(true)
    setError(null)
    setNotice(null)
    try {
      const result = await api.refreshGuides()
      const parts = [
        result.loaded.length
          ? `Added ${result.loaded.join(", ")}.`
          : "No new guide drafts or versions.",
      ]
      if (result.problems?.length) {
        parts.push(`Not added:\n${result.problems.map((problem) => `• ${problem}`).join("\n")}`)
      }
      setNotice(parts.join(" "))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not check for new guide drafts.")
    } finally {
      setRefreshing(false)
    }
    await load(false)
  }

  const shown = useMemo(
    () => (filter === "all" ? guides : guides.filter((guide) => guide.status === filter)),
    [filter, guides],
  )

  useEffect(() => {
    void load()
  }, [])

  return (
    <StudioShell
      active="guides"
      actions={
        <>
          <div className="hidden items-center gap-2 md:flex">
            {canPublish ? (
              <>
                <ActionButton size="compact" disabled={refreshing} onClick={() => void refresh()}>
                  <RefreshCw className={refreshing ? "animate-spin" : undefined} />
                  {refreshing ? "Checking" : "Refresh"}
                </ActionButton>
                <ActionButton size="compact" asChild>
                  <Link to="/guides/import">
                    <FileJson />
                    Import
                  </Link>
                </ActionButton>
              </>
            ) : null}
            <ActionButton size="compact" variant="primary" asChild>
              <Link to="/guides/new">
                <Plus />
                New guide
              </Link>
            </ActionButton>
          </div>
          <IconButton className="md:hidden" aria-label="More actions" onClick={() => setMenuOpen(true)}>
            <MoreHorizontal />
          </IconButton>
        </>
      }
    >
      <PageTitle title="Guides" subtitle="Curated poem plans, ready to read through." />

      <ChipRow label="Filter guides" value={filter} options={FILTERS} onChange={setFilter} className="mb-4" />

      <div className="mb-2.5 flex items-baseline justify-between text-[13px] text-bamba-muted">
        {loading ? (
          <Bone className="h-3.5 w-16 self-center" />
        ) : (
          <span>
            {shown.length} {shown.length === 1 ? "guide" : "guides"}
            {filter === "all" ? "" : ` · ${statusLabel(filter).toLowerCase()}`}
          </span>
        )}
        <span>Newest first</span>
      </div>

      <div className="flex flex-col gap-4">
        {notice ? (
          <Banner onDismiss={() => setNotice(null)}>
            <span className="whitespace-pre-wrap">{notice}</span>
          </Banner>
        ) : null}
        {error ? (
          <Banner tone="warn" role="alert">
            {error}
          </Banner>
        ) : null}
        {loading ? <GuideListSkeleton /> : null}

        {!loading && guides.length === 0 && !error ? (
          <ListSurface>
            <div className="px-5 py-8 text-center">
              <h2 className="font-heading text-2xl font-semibold">Nothing here yet</h2>
              <p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-bamba-muted">
                Start a guide from a poem's text.
              </p>
              <ActionButton variant="primary" className="mt-5" asChild>
                <Link to="/guides/new">
                  <Plus />
                  New guide
                </Link>
              </ActionButton>
            </div>
          </ListSurface>
        ) : null}

        {!loading && shown.length > 0 ? (
          <ListSurface>
            {shown.map((guide) => (
              <ListRow key={guide.id} to={`/guides/${guide.id}`} className="items-start py-4">
                <span className="min-w-0 flex-1">
                  <span className="block font-heading text-[21px] leading-tight font-semibold">{guide.title}</span>
                  <span className="mt-0.5 block text-sm text-bamba-muted">
                    {guide.poemTitle} by {guide.poemAuthor} · {guide.sessionCount}{" "}
                    {guide.sessionCount === 1 ? "session" : "sessions"}
                    {` · v${guide.contentVersion}`}
                    {guide.savedVersionCount
                      ? ` · ${guide.savedVersionCount} ${guide.savedVersionCount === 1 ? "version" : "versions"} kept`
                      : ""}
                  </span>
                  <span className="mt-2 flex items-center gap-2 text-[13px] font-semibold text-bamba-quiet md:hidden">
                    <StateDot tone={statusTone(guide.status)} label={statusLabel(guide.status)} />
                    {statusLabel(guide.status)}
                    {guide.newerVersion ? <NewVersionPill guide={guide} /> : null}
                  </span>
                </span>
                <span className="mt-0.5 hidden shrink-0 items-center gap-2 md:flex">
                  {guide.newerVersion ? <NewVersionPill guide={guide} /> : null}
                  <GuideStatusPill status={guide.status} />
                </span>
              </ListRow>
            ))}
          </ListSurface>
        ) : null}

        {!loading && guides.length > 0 && shown.length === 0 ? (
          <p className="rounded-xl border border-bamba-border bg-bamba-surface p-5 text-sm text-bamba-muted">
            No guide matches that filter right now.
          </p>
        ) : null}
      </div>

      <Sheet open={menuOpen} onOpenChange={setMenuOpen} title="Guides">
        <ActionList
          items={[
            {
              key: "new",
              icon: Plus,
              title: "New guide",
              description: "Start a guide from a poem's text",
              to: "/guides/new",
            },
            // Files come in through a publisher only.
            ...(canPublish
              ? [
                  {
                    key: "refresh",
                    icon: RefreshCw,
                    title: refreshing ? "Checking" : "Refresh",
                    description: "Look in guides/json for new drafts and versions",
                    onSelect: () => void refresh(),
                  },
                  {
                    key: "import",
                    icon: FileJson,
                    title: "Import guide",
                    description: "Paste or pick a guided-plan JSON file",
                    to: "/guides/import",
                  },
                ]
              : []),
          ]}
        />
      </Sheet>
    </StudioShell>
  )
}

const SKELETON_TITLE_WIDTHS = ["w-3/5", "w-2/5", "w-1/2", "w-[45%]"]

/** The shape of the guide list while it loads. */
function GuideListSkeleton() {
  return (
    <div role="status" aria-busy="true">
      <span className="sr-only">Loading guides</span>
      <ListSurface>
        {SKELETON_TITLE_WIDTHS.map((width, index) => (
          <ListRow key={index} className="items-start py-4 hover:bg-transparent">
            <span className="flex min-w-0 flex-1 flex-col">
              <Bone className={`h-6 ${width}`} />
              <Bone className="mt-2 h-3.5 w-4/5 md:w-3/5" />
              <Bone className="mt-3 h-3.5 w-24 md:hidden" />
            </span>
            <Bone className="mt-0.5 hidden h-6 w-24 shrink-0 rounded-full md:block" />
          </ListRow>
        ))}
      </ListSurface>
    </div>
  )
}

/** Studio holds a later version than the one in exports/. */
function NewVersionPill({ guide }: { guide: GuideSummary }) {
  return (
    <span title={`exports/ holds version ${guide.publishedVersion}. Studio holds version ${guide.newerVersion}, not published yet.`}>
      <Pill tone="warn" withDot>
        New version
      </Pill>
    </span>
  )
}
