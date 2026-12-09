import { Check, ChevronRight, Circle } from "lucide-react"

import { AttributionLine, OWN_WORK_HINT } from "@/components/AttributionLine"
import { ActionButton } from "@/components/bamba/Button"
import { Sheet } from "@/components/bamba/Sheet"
import { ListSurface } from "@/components/bamba/Surface"
import { isPublished, type ReadinessCheck } from "@/features/editor/guideHelpers"
import { approvalCopy } from "@/lib/approvalCopy"
import { useAuth } from "@/lib/auth"
import type { GuideDetail } from "@/lib/types"
import { cn } from "@/lib/utils"

function unsettled(checks: ReadinessCheck[]) {
  return checks.filter((check) => !check.ok)
}

/** A quiet line that says how far the guide is from being publishable. */
export function ReadinessStrip({
  checks,
  published,
  onOpen,
  className,
}: {
  checks: ReadinessCheck[]
  // The version number when exports/ holds it already.
  published?: number | null
  onOpen: () => void
  className?: string
}) {
  const open = unsettled(checks)
  const ready = open.length === 0 || published != null
  // Say what to do next, not that approval is pending: that is the last step.
  const first = open.find((check) => check.key !== "approved") ?? open[0]
  return (
    <button
      type="button"
      onClick={onOpen}
      className={cn(
        "flex w-full items-center gap-3 rounded-field border p-3.5 text-left transition",
        ready
          ? "border-bamba-warn-border bg-bamba-chip-fill hover:brightness-[0.99]"
          : "border-bamba-warn-border bg-bamba-warn-fill hover:brightness-[0.99]",
        className,
      )}
    >
      <span
        className={cn(
          "inline-flex size-9 shrink-0 items-center justify-center rounded-full",
          ready ? "bg-bamba-surface text-bamba-glow" : "bg-bamba-surface text-bamba-block-ink",
        )}
      >
        {ready ? <Check className="size-5" /> : <Circle className="size-5" />}
      </span>
      <span className="min-w-0 flex-1">
        <span className="block text-[15px] font-semibold text-bamba-glow">
          {published != null
            ? `Version ${published} is published`
            : ready
              ? "Ready to publish"
              : `${open.length} ${open.length === 1 ? "thing" : "things"} to settle`}
        </span>
        <span className="mt-0.5 block truncate text-[13px] text-bamba-hint">
          {published != null
            ? "Your next edit starts a new version"
            : ready
              ? "All four checks pass"
              : (first?.reasons?.[0] ?? first?.detail ?? first?.label)}
        </span>
      </span>
      <ChevronRight className="size-5 shrink-0 text-bamba-hint" />
    </button>
  )
}

export function ReadinessList({ checks }: { checks: ReadinessCheck[] }) {
  return (
    <ListSurface>
      {checks.map((check) => (
        <div key={check.key} className="px-4 py-3">
          <div className="flex min-h-6 items-center gap-3">
            {check.ok ? (
              <Check className="size-5 shrink-0 text-bamba-glow" />
            ) : (
              <Circle className="size-5 shrink-0 text-bamba-hint" />
            )}
            <span className={cn("flex-1 text-[15px]", check.ok ? "" : "text-bamba-muted")}>{check.label}</span>
            {check.detail ? <span className="shrink-0 text-[13px] text-bamba-hint">{check.detail}</span> : null}
          </div>
          {/* Name what the check waits on. A count on its own greys Approve without saying why. */}
          {!check.ok && check.reasons?.length ? (
            <ul className="mt-2 ml-8 flex flex-col gap-1.5">
              {check.reasons.map((reason, index) => (
                <li key={index} className="text-[13px] leading-relaxed text-bamba-hint">
                  {reason}
                </li>
              ))}
            </ul>
          ) : null}
        </div>
      ))}
    </ListSurface>
  )
}

/**
 * Approve and publish, with the four export conditions in front of the editor.
 * Publish writes the export on the Studio machine; Git stays a laptop job.
 */
export function PublishSheet({
  open,
  onOpenChange,
  guide,
  checks,
  warnings,
  ready,
  canApprove,
  publishable,
  readOnly,
  onApprove,
  onPublish,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  guide: GuideDetail
  checks: ReadinessCheck[]
  warnings: number
  ready: boolean
  canApprove: boolean
  publishable: boolean
  readOnly: boolean
  onApprove: () => void
  onPublish: () => void
}) {
  const approved = guide.status === "approved" || guide.status === "exported"
  const left = unsettled(checks).length
  const published = isPublished(guide)
  const { canPublish, approvesOwnWork } = useAuth()
  return (
    <Sheet
      open={open}
      onOpenChange={onOpenChange}
      title={published ? `Version ${guide.contentVersion} is published` : ready ? "Ready to publish" : "Before you publish"}
      description={
        published
          ? "A published version never changes. Your next edit starts a new version, which you approve and publish in turn."
          : ready
            ? "All four checks pass."
            : `${left} ${left === 1 ? "check is" : "checks are"} still open. Settle them, then approve.`
      }
    >
      <ReadinessList checks={checks} />

      <AttributionLine item={guide} className="mt-3 text-[13px] leading-relaxed text-bamba-muted" />

      {warnings > 0 ? (
        <p className="mt-3 text-[13px] text-bamba-hint">
          {warnings} {warnings === 1 ? "warning" : "warnings"} do not block the export.
        </p>
      ) : null}

      <div className="mt-4 flex items-center gap-3 rounded-field border border-bamba-border p-3.5">
        <span className="min-w-0 flex-1">
          <span className="block text-[15px] font-semibold">
            {published ? `exports/ holds version ${guide.publishedVersion}` : `Publishes as version ${guide.contentVersion}`}
          </span>
          <span className="mt-0.5 block text-[13px] leading-relaxed text-bamba-hint">
            {published
              ? `Edit the guide to start version ${guide.nextFreeVersion ?? guide.contentVersion + 1}. Studio numbers versions by itself.`
              : guide.publishedVersion != null
                ? `Not published yet. exports/ holds version ${guide.publishedVersion}.`
                : "Not published yet. This is the first version in exports/."}
          </span>
        </span>
      </div>

      <div className="mt-3 rounded-field bg-bamba-quiet-surface p-3.5">
        <div className="mb-1.5 text-[11px] font-semibold tracking-[0.12em] text-bamba-muted uppercase">Writes to</div>
        <div className="font-mono text-xs leading-relaxed break-all text-bamba-quiet">
          exports/curated_poems/&lt;poet&gt;--&lt;poem&gt;/guided_plan.json
        </div>
      </div>

      <div className="mt-5 flex flex-col gap-2.5">
        {!approved && guide.status !== "in_review" ? (
          <p className="text-center text-[13px] leading-relaxed text-bamba-hint">
            {approvalCopy(approvesOwnWork).fromMenu}
          </p>
        ) : null}
        {!approved && guide.status === "in_review" && guide.youWorkedOnThis ? (
          <p className="text-center text-[13px] leading-relaxed text-bamba-hint">{OWN_WORK_HINT}</p>
        ) : null}
        {!approved ? (
          <ActionButton variant="primary" size="pinned" disabled={!canApprove || readOnly} onClick={onApprove}>
            Approve
          </ActionButton>
        ) : null}
        {canPublish ? (
          <ActionButton variant="primary" size="pinned" disabled={!publishable} onClick={onPublish}>
            {published ? "Published" : "Publish"}
          </ActionButton>
        ) : (
          <p className="text-center text-[13px] leading-relaxed text-bamba-hint">
            A publisher looks over approved guides and publishes them.
          </p>
        )}
      </div>

      <p className="mt-3 text-center text-[13px] leading-relaxed text-bamba-hint">
        Publish saves the file on the Studio server and sends it to the app's content by itself.
      </p>
    </Sheet>
  )
}
