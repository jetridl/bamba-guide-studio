import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react"

import { ActionButton } from "@/components/bamba/Button"
import { UNREACHABLE } from "@/lib/api"

export type Role = "editor" | "publisher" | "admin"

export type Me = {
  email: string
  name: string
  role: Role | null
  active: boolean
  authMode: "cloudflare" | "dev"
  signOutUrl: string | null
}

const RANK: Record<Role, number> = { editor: 1, publisher: 2, admin: 3 }

export const ROLE_LABELS: Record<Role, string> = { editor: "Editor", publisher: "Publisher", admin: "Admin" }

export const ROLE_HINTS: Record<Role, string> = {
  editor: "Writes and edits guides and Journeys, leaves notes, and approves other people's work.",
  publisher: "Also publishes, downloads, imports files, refreshes from disk and restores older versions.",
  admin: "Also adds people and sets their roles, and approves their own work.",
}

/** True when the role includes the minimum role. Each role can do what the one before it can. */
export function hasRole(role: Role | null | undefined, minimum: Role): boolean {
  return Boolean(role && RANK[role] >= RANK[minimum])
}

type AuthState = {
  me: Me
  canPublish: boolean
  isAdmin: boolean
  // Outside the two-person rule: writes, marks in review, approves and
  // publishes alone. Mirrors may_approve_own_work in the backend.
  approvesOwnWork: boolean
  reload: () => void
}

const AuthContext = createContext<AuthState | null>(null)

/** The signed-in user. Only used below <AuthGate>, which never renders the Studio without one. */
export function useAuth(): AuthState {
  const state = useContext(AuthContext)
  if (!state) throw new Error("useAuth needs <AuthGate>.")
  return state
}

type Loaded =
  | { kind: "loading" }
  | { kind: "ready"; me: Me }
  | { kind: "signed-out"; message: string }
  | { kind: "error"; message: string }

async function fetchMe(): Promise<Loaded> {
  let response: Response
  try {
    response = await fetch(`${import.meta.env.VITE_API_BASE_URL ?? "/api"}/me`)
  } catch {
    // An ended Cloudflare session redirects to its sign-in page, which a fetch cannot follow.
    return { kind: "signed-out", message: "Your sign-in may have ended. Reload the page to sign in again." }
  }
  if (response.status === 401) {
    return { kind: "signed-out", message: "Your sign-in has ended. Reload the page to sign in again." }
  }
  if (!response.ok) return { kind: "error", message: UNREACHABLE }
  return { kind: "ready", me: (await response.json()) as Me }
}

/**
 * Loads who is signed in before anything else. Someone without a role, or
 * switched off, sees a calm page that says so, never a half-working Studio.
 */
export function AuthGate({ children }: { children: ReactNode }) {
  const [state, setState] = useState<Loaded>({ kind: "loading" })
  const load = useCallback(() => {
    void fetchMe().then(setState)
  }, [])
  useEffect(load, [load])

  if (state.kind === "loading") {
    return <Quiet title="Bamba Studio" body="Opening the Studio…" />
  }
  if (state.kind === "signed-out" || state.kind === "error") {
    return (
      <Quiet title="Bamba Studio" body={state.message}>
        <ActionButton variant="primary" onClick={() => window.location.reload()}>
          Reload
        </ActionButton>
      </Quiet>
    )
  }
  const { me } = state
  if (!me.active || !me.role) {
    return (
      <Quiet
        title={me.active ? "Almost there" : "No access"}
        body={
          me.active
            ? `You are signed in as ${me.email}, but you don't have a role in the Studio yet. Ask the admin to add you, then reload this page.`
            : `${me.email} no longer has access to the Studio. Ask the admin if this is a mistake.`
        }
      >
        <ActionButton onClick={load}>Check again</ActionButton>
        {me.signOutUrl ? (
          <ActionButton variant="ghost" asChild>
            <a href={me.signOutUrl}>Sign out</a>
          </ActionButton>
        ) : null}
      </Quiet>
    )
  }
  return (
    <AuthContext.Provider
      value={{
        me,
        canPublish: hasRole(me.role, "publisher"),
        isAdmin: hasRole(me.role, "admin"),
        approvesOwnWork: hasRole(me.role, "admin"),
        reload: load,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

function Quiet({ title, body, children }: { title: string; body: string; children?: ReactNode }) {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-linear-to-b from-bamba-bg-top to-bamba-bg px-5 text-bamba-ink">
      <div className="w-full max-w-md text-center">
        <h1 className="font-heading text-4xl font-semibold">{title}</h1>
        <p className="mt-4 text-[15px] leading-relaxed text-bamba-muted">{body}</p>
        {children ? <div className="mt-6 flex flex-wrap justify-center gap-3">{children}</div> : null}
      </div>
    </div>
  )
}
