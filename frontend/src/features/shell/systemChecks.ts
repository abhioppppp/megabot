import type { IntegrationStatus } from '@/features/settings/settingsApi'
import type { HealthResponse } from '@/hooks/useHealth'

export type CheckState = 'ok' | 'error' | 'off' | 'checking'

export interface SystemCheck {
  id: 'api' | 'db' | 'vector' | 'mcp'
  label: string
  description: string
  state: CheckState
  detail: string | null
}

export interface SystemInputs {
  health: HealthResponse | undefined
  healthFailed: boolean
  integrations: IntegrationStatus[] | undefined
  integrationsFailed: boolean
}

const MCP_SUFFIX = '_mcp'

function healthState(inputs: SystemInputs, value: 'ok' | 'error' | undefined): CheckState {
  if (inputs.healthFailed) {
    return 'error'
  }
  return value ?? 'checking'
}

function mcpCheck(inputs: SystemInputs): SystemCheck {
  const base = { id: 'mcp' as const, label: 'MCP', description: 'External tool servers' }
  if (inputs.integrationsFailed) {
    return { ...base, state: 'error', detail: 'Could not read the tool status.' }
  }
  if (inputs.integrations === undefined) {
    return { ...base, state: 'checking', detail: null }
  }
  const servers = inputs.integrations.filter((integration) => integration.name.endsWith(MCP_SUFFIX))
  if (servers.length === 0) {
    return { ...base, state: 'off', detail: 'No MCP server is configured.' }
  }
  const failed = servers.find((server) => server.state === 'failed')
  if (failed !== undefined) {
    return { ...base, state: 'error', detail: `${failed.label}: ${failed.detail ?? 'failed'}` }
  }
  if (servers.every((server) => server.state === 'disabled')) {
    return { ...base, state: 'off', detail: servers.map((server) => `${server.label} is turned off.`).join(' ') }
  }
  const connected = servers.filter((server) => server.state === 'connected')
  return { ...base, state: 'ok', detail: `Connected: ${connected.map((server) => server.label).join(', ')}` }
}

export function systemChecks(inputs: SystemInputs): SystemCheck[] {
  const apiState: CheckState = inputs.healthFailed ? 'error' : inputs.health === undefined ? 'checking' : 'ok'
  return [
    {
      id: 'api',
      label: 'API',
      description: 'The GenWorxBot server',
      state: apiState,
      detail: inputs.healthFailed ? 'The server did not answer.' : null,
    },
    { id: 'db', label: 'DB', description: 'SQLite app database', state: healthState(inputs, inputs.health?.db), detail: null },
    {
      id: 'vector',
      label: 'Vector',
      description: 'sqlite-vec search index',
      state: healthState(inputs, inputs.health?.vector),
      detail: null,
    },
    mcpCheck(inputs),
  ]
}

export function overallState(checks: readonly SystemCheck[]): CheckState {
  if (checks.some((check) => check.state === 'error')) {
    return 'error'
  }
  return checks.some((check) => check.state === 'checking') ? 'checking' : 'ok'
}

export function statusSummary(checks: readonly SystemCheck[]): string {
  const problems = checks.filter((check) => check.state === 'error').length
  if (problems > 0) {
    return problems === 1 ? '1 problem' : `${problems} problems`
  }
  return checks.some((check) => check.state === 'checking') ? 'Checking' : 'All systems working'
}
