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

export interface RequestOptions {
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

export async function readErrorMessage(response: Response, fallback: string): Promise<string> {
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

export function buildHeaders(hasBody: boolean): Headers {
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

type HttpMethod = 'GET' | 'POST' | 'DELETE'

const NO_CONTENT_STATUS = 204

export function handleUnauthorized(response: Response, options: RequestOptions = {}): void {
  if (response.status === 401 && !options.skipAuthRedirect) {
    useAuthStore.getState().logout()
  }
}

function encodeBody(body: unknown): BodyInit | undefined {
  if (body === undefined) {
    return undefined
  }
  return body instanceof FormData ? body : JSON.stringify(body)
}

async function requestJson<ResponseBody>(
  method: HttpMethod,
  path: string,
  body: unknown,
  options: RequestOptions,
): Promise<ResponseBody> {
  const isJsonBody = body !== undefined && !(body instanceof FormData)
  const response = await fetch(`${apiUrl}${path}`, {
    method,
    headers: buildHeaders(isJsonBody),
    body: encodeBody(body),
  })
  handleUnauthorized(response, options)
  if (!response.ok) {
    const fallback = `${method} ${path} failed with ${response.status}`
    throw new ApiError(response.status, await readErrorMessage(response, fallback))
  }
  if (response.status === NO_CONTENT_STATUS) {
    return undefined as ResponseBody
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

export function deleteJson(path: string, options: RequestOptions = {}): Promise<void> {
  return requestJson<void>('DELETE', path, undefined, options)
}

export function postForm<ResponseBody>(
  path: string,
  form: FormData,
  options: RequestOptions = {},
): Promise<ResponseBody> {
  return requestJson<ResponseBody>('POST', path, form, options)
}
