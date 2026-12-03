import { useAuthStore } from '@/stores/authStore'

const DEFAULT_API_URL = 'http://localhost:8000'

export const apiUrl: string = import.meta.env.VITE_API_URL || DEFAULT_API_URL

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

interface RequestOptions {
  skipAuthRedirect?: boolean
}

interface ValidationIssue {
  msg?: string
}

function describeErrorDetail(detail: unknown, fallback: string): string {
  if (typeof detail === 'string') {
    return detail
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((issue: ValidationIssue) => issue.msg)
      .filter((message): message is string => typeof message === 'string')
    if (messages.length > 0) {
      return messages.join('. ')
    }
  }
  return fallback
}

async function readErrorMessage(response: Response, fallback: string): Promise<string> {
  try {
    const body: unknown = await response.json()
    if (body !== null && typeof body === 'object' && 'detail' in body) {
      return describeErrorDetail(body.detail, fallback)
    }
  } catch {
    return fallback
  }
  return fallback
}

function buildHeaders(hasBody: boolean): Headers {
  const headers = new Headers()
  if (hasBody) {
    headers.set('Content-Type', 'application/json')
  }
  const token = useAuthStore.getState().token
  if (token !== null) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  return headers
}

async function requestJson<ResponseBody>(
  method: 'GET' | 'POST',
  path: string,
  body: unknown,
  options: RequestOptions,
): Promise<ResponseBody> {
  const hasBody = body !== undefined
  const response = await fetch(`${apiUrl}${path}`, {
    method,
    headers: buildHeaders(hasBody),
    body: hasBody ? JSON.stringify(body) : undefined,
  })
  if (response.status === 401 && !options.skipAuthRedirect) {
    useAuthStore.getState().logout()
  }
  if (!response.ok) {
    const fallback = `${method} ${path} failed with ${response.status}`
    throw new ApiError(response.status, await readErrorMessage(response, fallback))
  }
  return (await response.json()) as ResponseBody
}

export function getJson<ResponseBody>(
  path: string,
  options: RequestOptions = {},
): Promise<ResponseBody> {
  return requestJson<ResponseBody>('GET', path, undefined, options)
}

export function postJson<ResponseBody>(
  path: string,
  body: unknown,
  options: RequestOptions = {},
): Promise<ResponseBody> {
  return requestJson<ResponseBody>('POST', path, body, options)
}
