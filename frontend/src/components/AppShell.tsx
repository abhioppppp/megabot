import { useQueryClient } from '@tanstack/react-query'
import { FileText, LogOut } from 'lucide-react'
import { NavLink, Outlet } from 'react-router'

import { HealthSummary } from '@/components/HealthBadges'
import { QuotaBadge } from '@/components/QuotaBadge'
import { Button } from '@/components/ui/button'
import { ThreadList } from '@/features/chat/ThreadList'
import { cn } from '@/lib/utils'
import { useAuthStore } from '@/stores/authStore'
import { useChatStreamStore } from '@/stores/chatStreamStore'

function AccountPanel() {
  const email = useAuthStore((state) => state.user?.email)
  const logout = useAuthStore((state) => state.logout)
  const resetStream = useChatStreamStore((state) => state.reset)
  const queryClient = useQueryClient()

  function handleLogout() {
    resetStream()
    logout()
    queryClient.clear()
  }

  return (
    <div className="grid gap-2 border-t border-sidebar-border px-3 pt-3">
      <QuotaBadge />
      <HealthSummary />
      <span className="truncate text-sm text-muted-foreground" title={email}>
        {email}
      </span>
      <Button variant="outline" size="sm" onClick={handleLogout}>
        <LogOut />
        Log out
      </Button>
    </div>
  )
}

function DocumentsLink() {
  return (
    <NavLink
      to="/documents"
      className={({ isActive }) =>
        cn(
          'flex items-center gap-2 rounded-md px-3 py-2 text-sm text-sidebar-foreground hover:bg-sidebar-accent',
          isActive && 'bg-sidebar-accent font-medium text-sidebar-accent-foreground',
        )
      }
    >
      <FileText className="size-4 text-muted-foreground" />
      Documents
    </NavLink>
  )
}

function Sidebar() {
  return (
    <aside className="flex w-64 shrink-0 flex-col gap-3 border-r border-sidebar-border bg-sidebar p-3">
      <div className="px-3 py-2 text-base font-semibold">Megabot</div>
      <DocumentsLink />
      <ThreadList />
      <AccountPanel />
    </aside>
  )
}

export function AppShell() {
  return (
    <div className="flex h-screen bg-background text-foreground">
      <Sidebar />
      <main className="min-w-0 flex-1">
        <Outlet />
      </main>
    </div>
  )
}
