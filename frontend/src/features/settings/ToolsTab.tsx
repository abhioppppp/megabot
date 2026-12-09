import { PlugZap, Wrench } from 'lucide-react'

import { StatusBadge, type StatusTone } from '@/components/kit/Badge'
import { SkeletonList } from '@/components/kit/Skeleton'
import { ErrorState } from '@/components/kit/States'
import { Surface, SurfaceHeader, SurfaceTitle } from '@/components/kit/Surface'
import { useIntegrations, type IntegrationState, type IntegrationStatus } from '@/features/settings/settingsApi'

const STATE_BADGES: Record<IntegrationState, { tone: StatusTone; label: string }> = {
  connected: { tone: 'success', label: 'Connected' },
  failed: { tone: 'error', label: 'Failed' },
  disabled: { tone: 'neutral', label: 'Disabled' },
}

function IntegrationCard({ integration }: { integration: IntegrationStatus }) {
  const badge = STATE_BADGES[integration.state]
  const failed = integration.state === 'failed'
  return (
    <li>
      <Surface className="grid gap-2">
        <SurfaceHeader>
          <SurfaceTitle className="flex items-center gap-2">
            <PlugZap className="size-4 text-route-tool" aria-hidden="true" />
            {integration.label}
          </SurfaceTitle>
          <StatusBadge tone={badge.tone}>{badge.label}</StatusBadge>
        </SurfaceHeader>
        {integration.detail !== null ? (
          <p className={failed ? 'text-xs break-words text-destructive' : 'text-xs text-muted-foreground'}>
            {failed ? `Reason: ${integration.detail}` : integration.detail}
          </p>
        ) : null}
        {integration.account !== null ? (
          <p className="text-xs text-muted-foreground">
            Account: <span className="text-foreground">{integration.account}</span>
          </p>
        ) : null}
        {integration.tools.length > 0 ? (
          <p className="text-xs text-muted-foreground">
            Tools: <span className="font-mono text-foreground">{integration.tools.join(', ')}</span>
          </p>
        ) : null}
      </Surface>
    </li>
  )
}

function ToolList({ tools }: { tools: string[] }) {
  if (tools.length === 0) {
    return <p className="text-xs text-muted-foreground">No tools are registered.</p>
  }
  return (
    <ul aria-label="Registered tools" className="flex flex-wrap gap-1.5">
      {tools.map((tool) => (
        <li
          key={tool}
          className="inline-flex items-center gap-1.5 rounded-full border border-route-tool/40 bg-route-tool/10 px-2.5 py-1 font-mono text-2xs text-route-tool"
        >
          <Wrench className="size-3" aria-hidden="true" />
          {tool}
        </li>
      ))}
    </ul>
  )
}

export function ToolsTab() {
  const { data, isPending, isError, refetch, isRefetching } = useIntegrations()
  if (isPending) {
    return <SkeletonList rows={4} />
  }
  if (isError) {
    return (
      <ErrorState
        title="Could not load the tools"
        message="The server did not return the integration status."
        onRetry={() => void refetch()}
        retrying={isRefetching}
      />
    )
  }
  return (
    <div className="grid gap-5">
      <section aria-labelledby="tools-registered" className="grid gap-2">
        <h2 id="tools-registered" className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
          Tools the planner can call
        </h2>
        <ToolList tools={data.tools} />
      </section>
      <section aria-labelledby="tools-integrations" className="grid gap-2">
        <h2 id="tools-integrations" className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
          Integrations
        </h2>
        <ul className="grid gap-3">
          {data.integrations.map((integration) => (
            <IntegrationCard key={integration.name} integration={integration} />
          ))}
        </ul>
      </section>
    </div>
  )
}
