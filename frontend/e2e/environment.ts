import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const FRONTEND_DIR = fileURLToPath(new URL('..', import.meta.url))
export const REPO_ROOT = path.resolve(FRONTEND_DIR, '..')
export const BACKEND_DIR = path.join(REPO_ROOT, 'backend')
export const AUTH_DIR = path.join(FRONTEND_DIR, 'e2e', '.auth')
export const SESSION_FILE = path.join(AUTH_DIR, 'session.json')
export const STORAGE_STATE_FILE = path.join(AUTH_DIR, 'state.json')
export const FIXTURES_DIR = path.join(FRONTEND_DIR, 'e2e', 'fixtures')

export const API_PORT = 8078
export const WEB_PORT = 4178
export const API_URL = `http://localhost:${API_PORT}`
export const WEB_URL = `http://localhost:${WEB_PORT}`
export const AUTH_STORAGE_KEY = 'megabot-auth'

export const BACKEND_ENV: Record<string, string> = {
  DATA_DIR: path.join(REPO_ROOT, 'data', 'e2e'),
  E2E_FAKE_LLM: 'true',
  OPENROUTER_API_KEY: 'e2e-fake-key',
  JWT_SECRET: 'e2e-only-secret-that-is-long-enough-for-hs256-signing',
  GOOGLE_CLIENT_ID: 'e2e-client.apps.googleusercontent.com',
  FRONTEND_ORIGIN: WEB_URL,
  ROUTER_MODELS: 'e2e/router-model',
  ANSWER_MODELS: 'e2e/answer-model',
  EMBEDDING_PROVIDER: 'openrouter',
  RAG_MAX_VECTOR_DISTANCE: '0.6',
  EMBEDDING_MODEL: 'e2e/embedding-model',
  PLANNER_MODE: 'decision',
  DECISION_MODEL: 'e2e/decision-model:free',
  EMBEDDING_DIM: '1024',
  DAILY_LIMIT: '1000',
  REQUESTS_PER_MINUTE: '1000',
  GITHUB_MCP_ENABLED: 'false',
  WIKIPEDIA_ENABLED: 'false',
  CACHE_ENABLED: 'false',
}

export const FRONTEND_ENV: Record<string, string> = {
  VITE_API_URL: API_URL,
  VITE_GOOGLE_CLIENT_ID: '',
}

export interface E2ESession {
  access_token: string
  token_type: 'bearer'
  user: { id: string; email: string; display_name: string | null; avatar_url: string | null; created_at: string }
}

export function authStorageValue(session: E2ESession): string {
  return JSON.stringify({ state: { token: session.access_token, user: session.user }, version: 0 })
}
