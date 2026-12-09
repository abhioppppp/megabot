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

type HttpMethod = 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'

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

export function patchJson<ResponseBody>(
  path: string,
  body: unknown,
  options: RequestOptions = {},
): Promise<ResponseBody> {
  return requestJson<ResponseBody>('PATCH', path, body, options)
}

export function putJson<ResponseBody>(
  path: string,
  body: unknown,
  options: RequestOptions = {},
): Promise<ResponseBody> {
  return requestJson<ResponseBody>('PUT', path, body, options)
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

export type UploadProgressHandler = (fraction: number) => void

function xhrHeaders(request: XMLHttpRequest): void {
  buildHeaders(false).forEach((value, name) => request.setRequestHeader(name, value))
}

async function xhrError(request: XMLHttpRequest, path: string): Promise<ApiError> {
  const response = new Response(request.responseText, { status: request.status })
  handleUnauthorized(response)
  const fallback = `POST ${path} failed with ${request.status}`
  return new ApiError(request.status, await readErrorMessage(response, fallback))
}

export function postFormWithProgress<ResponseBody>(
  path: string,
  form: FormData,
  onProgress: UploadProgressHandler,
): Promise<ResponseBody> {
  return new Promise<ResponseBody>((resolve, reject) => {
    const request = new XMLHttpRequest()
    request.open('POST', `${apiUrl}${path}`)
    xhrHeaders(request)
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) {
        onProgress(event.loaded / event.total)
      }
    }
    request.onerror = () => reject(new Error('Could not reach the server.'))
    request.onabort = () => reject(new Error('The upload was cancelled.'))
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) {
        onProgress(1)
        resolve(JSON.parse(request.responseText) as ResponseBody)
        return
      }
      void xhrError(request, path).then(reject)
    }
    request.send(form)
  })
}
