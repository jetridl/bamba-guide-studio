import { useState } from "react"
import { ArrowLeft, BookLock, Check, Download, Eye, FileJson, History, Save, SunMoon } from "lucide-react"

import { ActionList, type ActionItem } from "@/components/bamba/ActionList"
import { ActionButton } from "@/components/bamba/Button"
import { Sheet } from "@/components/bamba/Sheet"
import { ListRow, ListSurface } from "@/components/bamba/Surface"
import { THEME_LABELS, useTheme } from "@/lib/theme"
import { formatVersionTimestamp, versionName } from "@/features/editor/guideHelpers"
import type { GuideDetail, GuideVersionSummary } from "@/lib/types"
import { statusLabel } from "@/components/bamba/pills"
import { approvalCopy } from "@/lib/approvalCopy"
import { useAuth } from "@/lib/auth"

/**
 * Everything the header used to carry, as a Bamba actions menu:
 * an icon, a title, and a line that says what it does.
 */
export function GuideActionsSheet({
  open,
  onOpenChange,
  guide,
  versions,
  onSaveVersion,
  onRestoreLatest,
  onExport,
  onMarkInReview,
  onSelectVersion,
  onOpenPoemText,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  guide: GuideDetail
  versions: GuideVersionSummary[]
  onSaveVersion: () => void
  onRestoreLatest: () => void
  onExport: () => void
  onMarkInReview: () => void
  onSelectVersion: (guideId: string) => void
  onOpenPoemText: () => void
}) {
  const [view, setView] = useState<"menu" | "versions">("menu")
  const { choice, cycle } = useTheme()
  const isLatest = guide.version === 0
  const { canPublish, approvesOwnWork } = useAuth()
  // An edit drops the approval, so the file waits until the editor approves again.
  const approved = guide.status === "approved" || guide.status === "exported"

  function close() {
    onOpenChange(false)
    setView("menu")
  }

  const items: ActionItem[] = [
    {
      key: "versions",
      icon: History,
      title: "Version history",
      description: "Read any version Studio holds",
      trailing: versions.length > 1 ? `${versions.length}` : undefined,
      onSelect: () => setView("versions"),
    },
    isLatest
      ? {
          key: "save-version",
          icon: Save,
          title: "Save version",
          description: `Keep this copy as version ${guide.contentVersion}`,
          onSelect: () => {
            close()
            onSaveVersion()
          },
        }
      : {
          key: "restore",
          icon: Save,
          title: "Use as latest",
          description: "Edit this version. Studio keeps the latest copy as a version first",
          disabled: !canPublish,
          disabledHint: "A publisher brings back older versions",
          onSelect: () => {
            close()
            onRestoreLatest()
          },
        },
    {
      key: "poem-text",
      icon: BookLock,
      title: "Poem text",
      description:
        guide.poem.textSource === "reader"
          ? guide.poem.editionText
            ? `The reader adds it · ${guide.poem.editionName ?? "edition not named"}`
            : "The reader adds it · edition text needed"
          : "Bundled with the guide",
      onSelect: () => {
        close()
        onOpenPoemText()
      },
    },
    {
      key: "mark-in-review",
      icon: Eye,
      title: "Mark in review",
      description: approvalCopy(approvesOwnWork).handOver,
      disabled: guide.status !== "draft",
      disabledHint: guide.status === "draft" ? undefined : "Only a draft can go into review",
      onSelect: () => {
        close()
        onMarkInReview()
      },
    },
    // Files leave and enter the Studio through a publisher only.
    ...(canPublish
      ? [
          {
            key: "download",
            icon: Download,
            title: "Download JSON",
            description: "The guide file, without publishing it",
            disabled: !approved,
            disabledHint: "Approve the guide before you download it",
            onSelect: () => {
              close()
              onExport()
            },
          },
          {
            key: "import-review",
            icon: FileJson,
            title: "Import review",
            description: "Load a review JSON file",
            to: `/guides/${guide.id}/reviews/import`,
          },
        ]
      : []),
    {
      key: "theme",
      icon: SunMoon,
      title: "Theme",
      description: "Day, night, or follow the device",
      trailing: THEME_LABELS[choice],
      onSelect: cycle,
    },
  ]

  return (
    <Sheet
      open={open}
      onOpenChange={(next) => {
        onOpenChange(next)
        if (!next) setView("menu")
      }}
      title={view === "menu" ? guide.poem.title : "Version history"}
      description={view === "menu" ? guide.poem.author : "Older versions open read only."}
    >
      {view === "menu" ? (
        <ActionList items={items} />
      ) : (
        <>
          <ListSurface>
            {versions
              // The copy on screen may have moved to a new version since the list loaded.
              .map((version) => (version.id === guide.id ? { ...version, contentVersion: guide.contentVersion, status: guide.status } : version))
              .map((version) => (
              <ListRow
                key={version.id}
                selected={version.id === guide.id}
                onClick={() => {
                  close()
                  onSelectVersion(version.id)
                }}
              >
                <span className="min-w-0 flex-1">
                  <span className="block text-[15px] font-medium">{versionName(version)}</span>
                  <span className="block text-[13px] text-bamba-muted">
                    {statusLabel(version.status)} · {formatVersionTimestamp(version.timestamp)}
                  </span>
                </span>
                {version.id === guide.id ? <Check className="size-5 shrink-0 text-bamba-glow" /> : null}
              </ListRow>
            ))}
          </ListSurface>
          <ActionButton className="mt-4 w-full" onClick={() => setView("menu")}>
            <ArrowLeft />
            Back
          </ActionButton>
        </>
      )}
    </Sheet>
  )
}
