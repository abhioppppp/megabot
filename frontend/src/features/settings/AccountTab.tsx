import { LogOut } from 'lucide-react'

import { Button } from '@/components/kit/Button'
import { Surface } from '@/components/kit/Surface'
import { AppearanceSection } from '@/features/settings/AppearanceSection'
import { useSignOut } from '@/hooks/useSignOut'
import { useAuthStore, type AuthUser } from '@/stores/authStore'

function initialOf(user: AuthUser): string {
  const source = user.display_name?.trim() || user.email
  return source.charAt(0).toUpperCase()
}

function joinedOn(createdAt: string): string {
  const date = new Date(createdAt)
  return Number.isNaN(date.getTime()) ? 'Unknown' : date.toLocaleDateString([], { year: 'numeric', month: 'long', day: 'numeric' })
}

function ProfileRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="grid gap-0.5 py-2.5 sm:grid-cols-[10rem_1fr] sm:gap-4">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm break-all text-foreground">{value}</dd>
    </div>
  )
}

export function AccountTab() {
  const user = useAuthStore((state) => state.user)
  const signOut = useSignOut()
  if (user === null) {
    return null
  }
  return (
    <div className="grid gap-4">
      <Surface className="grid gap-4">
        <div className="flex items-center gap-3">
          {user.avatar_url ? (
            <img src={user.avatar_url} alt="" className="size-11 rounded-full border border-glass-border object-cover" />
          ) : (
            <span
              aria-hidden="true"
              className="grid size-11 place-items-center rounded-full bg-primary font-heading text-lg font-semibold text-primary-foreground"
            >
              {initialOf(user)}
            </span>
          )}
          <div className="grid min-w-0">
            <p className="truncate font-heading text-base font-semibold">{user.display_name ?? user.email}</p>
            <p className="truncate text-xs text-muted-foreground">Signed in</p>
          </div>
        </div>
        <dl className="divide-y divide-border/60 border-t border-border/60">
          <ProfileRow label="Email" value={user.email} />
          <ProfileRow label="Display name" value={user.display_name ?? 'Not set'} />
          <ProfileRow label="Member since" value={joinedOn(user.created_at)} />
        </dl>
      </Surface>
      <AppearanceSection />
      <Surface className="flex flex-wrap items-center justify-between gap-3">
        <div className="grid gap-0.5">
          <p className="text-sm font-medium">Sign out</p>
          <p className="text-xs text-muted-foreground">Your chats and documents stay on the server for your next sign-in.</p>
        </div>
        <Button variant="outline" onClick={signOut}>
          <LogOut aria-hidden="true" />
          Sign out
        </Button>
      </Surface>
    </div>
  )
}
