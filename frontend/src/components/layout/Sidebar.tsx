import { Keyboard, LogOut, Plus, Search, Settings, X } from 'lucide-react'
import { Link, useNavigate } from 'react-router'

import { Button, IconButton } from '@/components/kit/Button'
import { iconButtonClassName } from '@/components/kit/styles'
import { BrandMark } from '@/components/layout/BrandMark'
import { QuotaBar } from '@/components/layout/QuotaBar'
import { SidebarDocuments } from '@/components/layout/SidebarDocuments'
import { SystemStatus } from '@/components/layout/SystemStatus'
import { ThemeToggle } from '@/components/layout/ThemeToggle'
import { keysFor } from '@/features/shell/shortcutCatalog'
import { ThreadList } from '@/features/threads/ThreadList'
import { useSignOut } from '@/hooks/useSignOut'
import { isApplePlatform, shortcutLabel } from '@/lib/shortcuts'
import { useAuthStore } from '@/stores/authStore'
import { useLayoutStore } from '@/stores/layoutStore'

function tooltipKeys(action: Parameters<typeof keysFor>[0]): string[] {
  const apple = isApplePlatform()
  return keysFor(action).map((key) => shortcutLabel(key, apple))
}

function SidebarHeader({ onClose }: { onClose?: () => void }) {
  const togglePalette = useLayoutStore((state) => state.togglePalette)
  return (
    <div className="flex items-center gap-1 px-1 pt-1">
      <div className="min-w-0 flex-1">
        <BrandMark />
      </div>
      <IconButton label="Command palette" icon={<Search />} size="sm" shortcut={tooltipKeys('palette')} onClick={togglePalette} />
      {onClose ? <IconButton label="Close sidebar" icon={<X />} size="sm" showTooltip={false} onClick={onClose} /> : null}
    </div>
  )
}

function NewChatButton({ onNavigate }: { onNavigate?: () => void }) {
  const navigate = useNavigate()
  function startChat() {
    navigate('/')
    onNavigate?.()
  }
  return (
    <Button variant="primary" onClick={startChat} className="justify-start">
      <Plus aria-hidden="true" />
      New chat
    </Button>
  )
}

function AccountPanel({ onNavigate }: { onNavigate?: () => void }) {
  const email = useAuthStore((state) => state.user?.email)
  const openShortcuts = useLayoutStore((state) => state.setShortcutsOpen)
  const signOut = useSignOut()

  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-2">
      <SystemStatus />
      <div className="flex items-center gap-1">
        <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground" title={email}>
          {email}
        </span>
        <ThemeToggle />
        <IconButton
          label="Keyboard shortcuts"
          icon={<Keyboard />}
          size="sm"
          shortcut={tooltipKeys('shortcuts')}
          onClick={() => openShortcuts(true)}
        />
        <Link
          to="/settings"
          onClick={onNavigate}
          aria-label="Settings"
          title="Settings"
          className={iconButtonClassName('ghost', 'sm')}
        >
          <Settings />
        </Link>
        <IconButton label="Log out" icon={<LogOut />} size="sm" onClick={signOut} />
      </div>
    </div>
  )
}

interface SidebarProps {
  onNavigate?: () => void
  onClose?: () => void
}

export function Sidebar({ onNavigate, onClose }: SidebarProps) {
  return (
    <div className="flex h-full min-h-0 flex-col gap-3 p-3">
      <SidebarHeader onClose={onClose} />
      <NewChatButton onNavigate={onNavigate} />
      <ThreadList onNavigate={onNavigate} />
      <SidebarDocuments onNavigate={onNavigate} />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3 border-t border-glass-border pt-3">
        <QuotaBar />
        <AccountPanel onNavigate={onNavigate} />
      </div>
    </div>
  )
}
