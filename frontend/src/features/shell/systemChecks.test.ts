import { describe, expect, it } from 'vitest'

import type { IntegrationStatus } from '@/features/settings/settingsApi'
import { overallState, statusSummary, systemChecks, type SystemInputs } from '@/features/shell/systemChecks'

const HEALTHY = { api: 'ok' as const, db: 'ok' as const, vector: 'ok' as const, fts5: 'ok' as const }

function github(state: IntegrationStatus['state'], detail: string | null = null): IntegrationStatus {
  return { name: 'github_mcp', label: 'GitHub (MCP)', state, detail, tools: [], account: null }
}

const WIKIPEDIA: IntegrationStatus = {
  name: 'wikipedia',
  label: 'Wikipedia',
  state: 'connected',
  detail: null,
  tools: [],
  account: null,
}

function inputs(overrides: Partial<SystemInputs>): SystemInputs {
  return { health: HEALTHY, healthFailed: false, integrations: [WIKIPEDIA, github('connected')], integrationsFailed: false, ...overrides }
}

function states(input: SystemInputs): Record<string, string> {
  return Object.fromEntries(systemChecks(input).map((check) => [check.id, check.state]))
}

describe('systemChecks', () => {
  it('reports everything working', () => {
    const checks = systemChecks(inputs({}))
    expect(states(inputs({}))).toEqual({ api: 'ok', db: 'ok', vector: 'ok', mcp: 'ok' })
    expect(overallState(checks)).toBe('ok')
    expect(statusSummary(checks)).toBe('All systems working')
  })

  it('shows checking before the first answer arrives', () => {
    const checks = systemChecks(inputs({ health: undefined, integrations: undefined }))
    expect(states(inputs({ health: undefined, integrations: undefined }))).toEqual({
      api: 'checking',
      db: 'checking',
      vector: 'checking',
      mcp: 'checking',
    })
    expect(statusSummary(checks)).toBe('Checking')
  })

  it('marks every server check as failed when the API is down', () => {
    const checks = systemChecks(inputs({ health: undefined, healthFailed: true }))
    expect(checks.filter((check) => check.state === 'error').map((check) => check.id)).toEqual(['api', 'db', 'vector'])
    expect(statusSummary(checks)).toBe('3 problems')
  })

  it('reports a database or vector failure', () => {
    expect(states(inputs({ health: { ...HEALTHY, vector: 'error' } })).vector).toBe('error')
  })

  it('reads the MCP state from the MCP integrations only', () => {
    const failed = systemChecks(inputs({ integrations: [WIKIPEDIA, github('failed', 'Bad credentials')] }))
    expect(failed[3]).toMatchObject({ state: 'error', detail: 'GitHub (MCP): Bad credentials' })
    expect(overallState(failed)).toBe('error')
    expect(statusSummary(failed)).toBe('1 problem')

    const disabled = systemChecks(inputs({ integrations: [github('disabled')] }))
    expect(disabled[3]).toMatchObject({ state: 'off', detail: 'GitHub (MCP) is turned off.' })
    expect(overallState(disabled)).toBe('ok')

    expect(systemChecks(inputs({ integrations: [WIKIPEDIA] }))[3]?.state).toBe('off')
  })
})
