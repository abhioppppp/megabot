import { Cpu, Gauge, ToggleRight, UserRound, Wrench, type LucideIcon } from 'lucide-react'
import type { ComponentType } from 'react'
import { useSearchParams } from 'react-router'

import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { AccountTab } from '@/features/settings/AccountTab'
import { FeaturesTab } from '@/features/settings/FeaturesTab'
import { ModelsTab } from '@/features/settings/ModelsTab'
import { QuotaTab } from '@/features/settings/QuotaTab'
import { ToolsTab } from '@/features/settings/ToolsTab'

export type SettingsTab = 'models' | 'features' | 'tools' | 'quota' | 'account'

interface TabDefinition {
  value: SettingsTab
  label: string
  icon: LucideIcon
  Panel: ComponentType
}

const SETTINGS_TABS: readonly TabDefinition[] = [
  { value: 'models', label: 'Models', icon: Cpu, Panel: ModelsTab },
  { value: 'features', label: 'Features', icon: ToggleRight, Panel: FeaturesTab },
  { value: 'tools', label: 'Tools', icon: Wrench, Panel: ToolsTab },
  { value: 'quota', label: 'Quota', icon: Gauge, Panel: QuotaTab },
  { value: 'account', label: 'Account', icon: UserRound, Panel: AccountTab },
]

const TAB_PARAM = 'tab'
const DEFAULT_TAB: SettingsTab = 'models'

function isSettingsTab(value: string | null): value is SettingsTab {
  return SETTINGS_TABS.some((tab) => tab.value === value)
}

function useSettingsTab() {
  const [searchParams, setSearchParams] = useSearchParams()
  const requested = searchParams.get(TAB_PARAM)
  const tab = isSettingsTab(requested) ? requested : DEFAULT_TAB

  function setTab(next: string) {
    setSearchParams(
      (current) => {
        const params = new URLSearchParams(current)
        params.set(TAB_PARAM, next)
        return params
      },
      { replace: true },
    )
  }

  return [tab, setTab] as const
}

export function SettingsPage() {
  const [tab, setTab] = useSettingsTab()
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto grid w-full max-w-3xl grid-cols-[minmax(0,1fr)] gap-6 px-4 py-8 sm:px-6">
        <header className="grid gap-1">
          <h1 className="font-heading text-2xl font-semibold">Settings</h1>
          <p className="max-w-2xl text-sm text-muted-foreground">
            What the server is running right now. Models, flags and tools are set in the server's .env file.
          </p>
        </header>
        <Tabs value={tab} onValueChange={setTab} className="gap-5">
          <div className="-mx-1 overflow-x-auto px-1 pb-1">
            <TabsList aria-label="Settings sections" className="glass h-10 rounded-xl">
              {SETTINGS_TABS.map(({ value, label, icon: Icon }) => (
                <TabsTrigger key={value} value={value} className="rounded-lg px-3 motion-fast">
                  <Icon aria-hidden="true" />
                  {label}
                </TabsTrigger>
              ))}
            </TabsList>
          </div>
          {SETTINGS_TABS.map(({ value, label, Panel }) => (
            <TabsContent key={value} value={value} className="rise-in">
              <h2 className="sr-only">{label}</h2>
              <Panel />
            </TabsContent>
          ))}
        </Tabs>
      </div>
    </div>
  )
}
