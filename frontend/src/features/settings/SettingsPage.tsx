import { CheckCircle2, CircleSlash, PlugZap, Wrench, XCircle } from 'lucide-react'

import { FeatureFlagsSection } from '@/features/settings/FeatureFlagsSection'
import { useIntegrations, type IntegrationState, type IntegrationStatus } from '@/features/settings/settingsApi'

const STATE_STYLES: Record<IntegrationState, { label: string; className: string; Icon: typeof CheckCircle2 }> = {
  connected: { label: 'Connected', className: 'border-emerald-400/40 bg-emerald-400/10 text-emerald-300', Icon: CheckCircle2 },
  failed: { label: 'Failed', className: 'border-destructive/40 bg-destructive/10 text-destructive', Icon: XCircle },
  disabled: { label: 'Disabled', className: 'border-border bg-muted/40 text-muted-foreground', Icon: CircleSlash },
}

export function StateBadge({ state }: { state: IntegrationState }) {
  const { label, className, Icon } = STATE_STYLES[state]
  return (
    <span className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs font-medium ${className}`}>
      <Icon className="size-3.5" aria-hidden="true" />
      {label}
    </span>
  )
}

function IntegrationCard({ integration }: { integration: IntegrationStatus }) {
  return (
    <li className="glass grid gap-2 rounded-xl p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-2 text-sm font-semibold">
          <PlugZap className="size-4 text-route-tool" aria-hidden="true" />
          {integration.label}
        </h3>
        <StateBadge state={integration.state} />
      </div>
      {integration.detail !== null && (
        <p className={integration.state === 'failed' ? 'text-xs break-words text-destructive' : 'text-xs text-muted-foreground'}>
          {integration.state === 'failed' ? `Reason: ${integration.detail}` : integration.detail}
        </p>
      )}
      {integration.account !== null && (
        <p className="text-xs text-muted-foreground">
          Account: <span className="text-foreground">{integration.account}</span>
        </p>
      )}
      {integration.tools.length > 0 && (
        <p className="text-xs text-muted-foreground">
          Tools: <span className="font-mono text-foreground">{integration.tools.join(', ')}</span>
        </p>
      )}
    </li>
  )
}

function ToolList({ tools }: { tools: string[] }) {
  return (
    <ul aria-label="Registered tools" className="flex flex-wrap gap-1.5">
      {tools.map((tool) => (
        <li
          key={tool}
          className="inline-flex items-center gap-1.5 rounded-full border border-route-tool/40 bg-route-tool/10 px-2.5 py-1 font-mono text-xs text-route-tool"
        >
          <Wrench className="size-3" aria-hidden="true" />
          {tool}
        </li>
      ))}
    </ul>
  )
}

function IntegrationsSection() {
  const { data, isPending, isError } = useIntegrations()
  if (isPending) {
    return <p className="text-sm text-muted-foreground">Loading integrations…</p>
  }
  if (isError) {
    return <p className="text-sm text-destructive">Could not load the integration status.</p>
  }
  return (
    <div className="grid gap-4">
      <ul className="grid gap-3">
        {data.integrations.map((integration) => (
          <IntegrationCard key={integration.name} integration={integration} />
        ))}
      </ul>
      <div className="grid gap-2">
        <h3 className="text-sm font-medium">Tools the planner can call</h3>
        <ToolList tools={data.tools} />
      </div>
    </div>
  )
}

export function SettingsPage() {
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto grid w-full max-w-3xl gap-6 px-6 py-8">
        <div>
          <h1 className="text-xl font-semibold">Settings</h1>
          <p className="text-sm text-muted-foreground">
            Integrations and feature flags are configured in the server's .env file. This page shows what is running.
          </p>
        </div>
        <section aria-labelledby="settings-integrations" className="grid gap-3">
          <h2 id="settings-integrations" className="text-sm font-medium tracking-wide text-muted-foreground uppercase">
            Integrations
          </h2>
          <IntegrationsSection />
        </section>
        <section aria-labelledby="settings-flags" className="grid gap-3">
          <h2 id="settings-flags" className="text-sm font-medium tracking-wide text-muted-foreground uppercase">
            Feature flags
          </h2>
          <FeatureFlagsSection />
        </section>
      </div>
    </div>
  )
}
