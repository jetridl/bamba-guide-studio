import type { ReactNode } from "react"
import { Link } from "react-router"

import { PageTitle, StudioShell } from "@/components/StudioShell"
import { ActionButton } from "@/components/bamba/Button"
import { ROLE_LABELS, hasRole, useAuth, type Role } from "@/lib/auth"

/** A page for one role and up. Others see why, not an error. The API checks the same rule. */
export function RequireRole({ role, children }: { role: Role; children: ReactNode }) {
  const { me } = useAuth()
  if (hasRole(me.role, role)) return <>{children}</>
  return (
    <StudioShell>
      <PageTitle
        title="Not for your role"
        subtitle={`This page is for a ${ROLE_LABELS[role].toLowerCase()}. You are signed in as ${me.name}, ${me.role ? ROLE_LABELS[me.role].toLowerCase() : "without a role"}.`}
      />
      <ActionButton asChild>
        <Link to="/guides">Back to guides</Link>
      </ActionButton>
    </StudioShell>
  )
}
