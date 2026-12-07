import { useQueryClient } from '@tanstack/react-query'
import { LogOut, Plus, Settings } from 'lucide-react'
import { Link, useNavigate } from 'react-router'

import { HealthSummary } from '@/components/HealthBadges'
import { BrandMark } from '@/components/layout/BrandMark'
import { QuotaBar } from '@/components/layout/QuotaBar'
import { SidebarDocuments } from '@/components/layout/SidebarDocuments'
import { Button, buttonVariants } from '@/components/ui/button'
import { ThreadList } from '@/features/chat/ThreadList'
import { useAuthStore } from '@/stores/authStore'
import { useChatStreamStore } from '@/stores/chatStreamStore'
import { useTraceStore } from '@/stores/traceStore'

function NewChatButton({ onNavigate }: { onNavigate?: () => void }) {
  const navigate = useNavigate()
  function startChat() {
    navigate('/')
    onNavigate?.()
  }
  return (
    <Button
      onClick={startChat}
      className="aurora-gradient h-9 justify-start gap-2 border-0 text-white shadow-[0_8px_24px_-8px_rgba(124,92,255,0.7)] hover:opacity-90"
    >
      <Plus aria-hidden="true" />
      New chat
    </Button>
  )
}

function AccountPanel({ onNavigate }: { onNavigate?: () => void }) {
  const email = useAuthStore((state) => state.user?.email)
  const logout = useAuthStore((state) => state.logout)
  const resetStream = useChatStreamStore((state) => state.reset)
  const resetTraces = useTraceStore((state) => state.reset)
  const queryClient = useQueryClient()

  function handleLogout() {
    resetStream()
    resetTraces()
    logout()
    queryClient.clear()
  }

  return (
    <div className="grid gap-2">
      <HealthSummary />
      <div className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground" title={email}>
          {email}
        </span>
        <Link
          to="/settings"
          onClick={onNavigate}
          aria-label="Settings"
          title="Settings"
          className={buttonVariants({ variant: 'ghost', size: 'icon-sm' })}
        >
          <Settings />
        </Link>
        <Button variant="ghost" size="icon-sm" onClick={handleLogout} aria-label="Log out" title="Log out">
          <LogOut />
        </Button>
      </div>
    </div>
  )
}

export function Sidebar({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <div className="flex h-full min-h-0 flex-col gap-4 p-3">
      <div className="px-1 pt-1">
        <BrandMark />
      </div>
      <NewChatButton onNavigate={onNavigate} />
      <ThreadList onNavigate={onNavigate} />
      <SidebarDocuments onNavigate={onNavigate} />
      <div className="grid gap-3 border-t border-glass-border pt-3">
        <QuotaBar />
        <AccountPanel onNavigate={onNavigate} />
      </div>
    </div>
  )
}
