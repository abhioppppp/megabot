import { useQueryClient } from '@tanstack/react-query'
import { FileText, LogOut, MessageSquare } from 'lucide-react'
import type { ReactNode } from 'react'

import { HealthBadges } from '@/components/HealthBadges'
import { QuotaBadge } from '@/components/QuotaBadge'
import { Button } from '@/components/ui/button'
import { useAuthStore } from '@/stores/authStore'

interface SidebarItemProps {
  icon: ReactNode
  label: string
}

function SidebarItem({ icon, label }: SidebarItemProps) {
  return (
    <li className="flex items-center gap-2 rounded-md px-3 py-2 text-sm text-sidebar-foreground hover:bg-sidebar-accent">
      {icon}
      <span>{label}</span>
    </li>
  )
}

function AccountPanel() {
  const email = useAuthStore((state) => state.user?.email)
  const logout = useAuthStore((state) => state.logout)
  const queryClient = useQueryClient()

  function handleLogout() {
    logout()
    queryClient.clear()
  }

  return (
    <div className="mt-auto grid gap-2 border-t border-sidebar-border px-3 pt-3">
      <QuotaBadge />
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

function Sidebar() {
  return (
    <aside className="flex w-60 shrink-0 flex-col border-r border-sidebar-border bg-sidebar p-3">
      <div className="px-3 py-2 text-base font-semibold">Megabot</div>
      <nav className="mt-4">
        <ul className="grid gap-1">
          <SidebarItem icon={<MessageSquare className="size-4" />} label="Chats" />
          <SidebarItem icon={<FileText className="size-4" />} label="Documents" />
        </ul>
      </nav>
      <AccountPanel />
    </aside>
  )
}

export function AppShell() {
  return (
    <div className="flex h-screen bg-background text-foreground">
      <Sidebar />
      <main className="flex flex-1 flex-col items-center justify-center gap-6 p-8">
        <h1 className="text-xl font-semibold">System status</h1>
        <HealthBadges />
      </main>
    </div>
  )
}
