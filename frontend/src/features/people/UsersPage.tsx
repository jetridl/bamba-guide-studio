import { useCallback, useEffect, useState } from "react"

import { PageTitle, StudioShell } from "@/components/StudioShell"
import { Banner } from "@/components/bamba/Banner"
import { ActionButton } from "@/components/bamba/Button"
import { Field, inputClass } from "@/components/bamba/Field"
import { Sheet } from "@/components/bamba/Sheet"
import { ListRow, ListSurface, Panel, SectionHeading } from "@/components/bamba/Surface"
import { Pill } from "@/components/bamba/pills"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { api } from "@/lib/api"
import { ROLE_HINTS, ROLE_LABELS, useAuth, type Role } from "@/lib/auth"
import type { StudioUser } from "@/lib/types"

const ROLES: Role[] = ["editor", "publisher", "admin"]
const TRIGGER = "h-12 w-full rounded-field border-bamba-chip-border bg-bamba-surface px-4 text-base"

function seen(value?: string | null) {
  if (!value) return "Not signed in yet"
  return `Last seen ${new Date(value).toLocaleDateString(undefined, { day: "numeric", month: "short" })}`
}

function RoleSelect({ value, onChange, disabled }: { value: Role; onChange: (role: Role) => void; disabled?: boolean }) {
  return (
    <Select value={value} onValueChange={(role) => onChange(role as Role)} disabled={disabled}>
      <SelectTrigger className={TRIGGER}>
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {ROLES.map((role) => (
          <SelectItem key={role} value={role}>
            {ROLE_LABELS[role]}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

/**
 * The admin's list of people. Cloudflare Access decides who can reach the
 * Studio; here each person gets a role. Someone who signs in before they have
 * one appears under "Waiting for a role".
 */
export function UsersPage() {
  const { me } = useAuth()
  const [users, setUsers] = useState<StudioUser[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState<StudioUser | null>(null)
  const [email, setEmail] = useState("")
  const [name, setName] = useState("")
  const [role, setRole] = useState<Role>("editor")

  const load = useCallback(() => {
    api
      .listUsers()
      .then(setUsers)
      .catch((caught: unknown) => setError(caught instanceof Error ? caught.message : "Could not load users."))
  }, [])
  useEffect(load, [load])

  async function run(action: () => Promise<unknown>, done?: string) {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      await action()
      if (done) setNotice(done)
      load()
      return true
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "That did not work.")
      return false
    } finally {
      setBusy(false)
    }
  }

  const waiting = users.filter((user) => user.role === null && user.active)
  const people = users.filter((user) => user.role !== null || !user.active)

  return (
    <StudioShell>
      <PageTitle
        title="Users"
        subtitle="Cloudflare Access decides who can reach the Studio. Here, each person gets a role."
      />
      <div className="flex flex-col gap-6">
        {notice ? <Banner onDismiss={() => setNotice(null)}>{notice}</Banner> : null}
        {error ? (
          <Banner tone="warn" role="alert" onDismiss={() => setError(null)}>
            {error}
          </Banner>
        ) : null}

        {waiting.length ? (
          <Panel>
            <SectionHeading title="Waiting for a role" meta={`${waiting.length}`} />
            <p className="mb-4 text-sm leading-relaxed text-bamba-muted">
              They signed in through Cloudflare Access but can't do anything yet.
            </p>
            <ListSurface>
              {waiting.map((user) => (
                <div key={user.id} className="flex flex-wrap items-center gap-3 px-4 py-3.5">
                  <span className="min-w-0 flex-1">
                    <span className="block text-[15px] font-semibold">{user.name}</span>
                    <span className="block text-[13px] text-bamba-muted">
                      {user.email} · {seen(user.lastSeenAt)}
                    </span>
                  </span>
                  <ActionButton
                    size="compact"
                    variant="primary"
                    disabled={busy}
                    onClick={() => void run(() => api.updateUser(user.id, { role: "editor" }), `${user.name} is an editor.`)}
                  >
                    Make editor
                  </ActionButton>
                  <ActionButton size="compact" disabled={busy} onClick={() => setEditing(user)}>
                    Other role
                  </ActionButton>
                </div>
              ))}
            </ListSurface>
          </Panel>
        ) : null}

        <Panel>
          <SectionHeading title="People" meta={`${people.length}`} />
          <ListSurface>
            {people.map((user) => (
              <ListRow key={user.id} onClick={() => setEditing(user)}>
                <span className="min-w-0 flex-1">
                  <span className="block text-[15px] font-semibold">
                    {user.name}
                    {user.email === me.email ? <span className="font-normal text-bamba-hint"> · you</span> : null}
                  </span>
                  <span className="block truncate text-[13px] text-bamba-muted">
                    {user.email} · {seen(user.lastSeenAt)}
                  </span>
                </span>
                {user.active ? (
                  <Pill tone={user.role === "admin" ? "warn" : "neutral"}>
                    {user.role ? ROLE_LABELS[user.role] : "No role"}
                  </Pill>
                ) : (
                  <Pill tone="neutral">Switched off</Pill>
                )}
              </ListRow>
            ))}
          </ListSurface>
        </Panel>

        <Panel>
          <SectionHeading title="Add someone" />
          <p className="mb-4 text-sm leading-relaxed text-bamba-muted">
            Add their email to the Cloudflare Access allowlist too, or they can't reach the Studio. You can also wait
            for them to sign in once: they appear above, waiting for a role.
          </p>
          <form
            className="flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault()
              void run(() => api.addUser({ email, name: name || undefined, role }), `Added ${email}.`).then((ok) => {
                if (ok) {
                  setEmail("")
                  setName("")
                  setRole("editor")
                }
              })
            }}
          >
            <div className="grid gap-4 md:grid-cols-2">
              <Field label="Email">
                <input className={inputClass} type="email" required value={email} onChange={(event) => setEmail(event.target.value)} />
              </Field>
              <Field label="Name" hint="Optional. Taken from the email if empty.">
                <input className={inputClass} value={name} onChange={(event) => setName(event.target.value)} />
              </Field>
            </div>
            <Field label="Role" hint={ROLE_HINTS[role]}>
              <RoleSelect value={role} onChange={setRole} />
            </Field>
            <ActionButton variant="primary" size="compact" className="self-start" type="submit" disabled={busy || !email}>
              Add
            </ActionButton>
          </form>
        </Panel>
      </div>

      {editing ? (
        <UserSheet
          key={editing.id}
          user={editing}
          isMe={editing.email === me.email}
          busy={busy}
          onClose={() => setEditing(null)}
          onSave={(changes, done) =>
            void run(() => api.updateUser(editing.id, changes), done).then((ok) => ok && setEditing(null))
          }
        />
      ) : null}
    </StudioShell>
  )
}

function UserSheet({
  user,
  isMe,
  busy,
  onClose,
  onSave,
}: {
  user: StudioUser
  isMe: boolean
  busy: boolean
  onClose: () => void
  onSave: (changes: { name?: string; role?: string; active?: boolean }, done: string) => void
}) {
  const [name, setName] = useState(user.name)
  const [role, setRole] = useState<Role>(user.role ?? "editor")
  return (
    <Sheet open onOpenChange={(open) => !open && onClose()} title={user.name} description={user.email}>
      <div className="flex flex-col gap-4">
        {user.locked ? (
          <p className="rounded-field bg-bamba-quiet-surface p-3 text-[13px] leading-relaxed text-bamba-quiet">
            Always an admin: set by STUDIO_ADMIN_EMAILS on the server, so the role cannot change here.
          </p>
        ) : null}
        <Field label="Name">
          <input className={inputClass} value={name} onChange={(event) => setName(event.target.value)} />
        </Field>
        <Field label="Role" hint={ROLE_HINTS[role]}>
          <RoleSelect value={role} onChange={setRole} disabled={user.locked} />
        </Field>
        <div className="flex flex-wrap gap-2">
          <ActionButton
            variant="primary"
            size="compact"
            disabled={busy}
            onClick={() => onSave({ name, role }, `Saved ${name}.`)}
          >
            Save
          </ActionButton>
          {!isMe && !user.locked ? (
            <ActionButton
              size="compact"
              disabled={busy}
              onClick={() =>
                onSave(
                  { active: !user.active },
                  user.active ? `${user.name} is switched off.` : `${user.name} is switched on again.`,
                )
              }
            >
              {user.active ? "Switch off" : "Switch on"}
            </ActionButton>
          ) : null}
        </div>
        {!isMe && !user.locked && user.active ? (
          <p className="text-[13px] leading-relaxed text-bamba-hint">
            Switching someone off stops them in the Studio at once. Take them off the Cloudflare Access allowlist too.
          </p>
        ) : null}
      </div>
    </Sheet>
  )
}
