import type { Attribution, Person } from "@/lib/types"

function names(people: (Person | null | undefined)[]) {
  return people.filter(Boolean).map((person) => (person as Person).name).join(", ")
}

/**
 * Who worked on this version: written by, marked in review by, approved by,
 * published by. The publisher reads it before publishing; whoever wrote or
 * marked a version in review does not approve it, unless they are an admin.
 */
export function AttributionLine({ item, className }: { item: Attribution; className?: string }) {
  const parts = [
    item.contributors?.length ? `Written by ${names(item.contributors)}` : null,
    item.submittedBy ? `marked in review by ${item.submittedBy.name}` : null,
    item.approvedBy ? `approved by ${item.approvedBy.name}` : null,
    item.publishedBy ? `published by ${item.publishedBy.name}` : null,
  ].filter(Boolean) as string[]
  if (!parts.length) return null
  const text = parts.join(" · ")
  return <p className={className}>{text.charAt(0).toUpperCase() + text.slice(1)}.</p>
}

export const OWN_WORK_HINT = "You worked on this version, so another editor approves it."
