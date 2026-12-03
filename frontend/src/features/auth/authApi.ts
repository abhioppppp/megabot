import { getJson, postJson } from '@/lib/api'
import type { AuthUser, TokenResponse } from '@/stores/authStore'

const PUBLIC_AUTH_REQUEST = { skipAuthRedirect: true }

export const googleClientId: string = import.meta.env.VITE_GOOGLE_CLIENT_ID ?? ''

export const isGoogleSignInConfigured: boolean = googleClientId.length > 0

export function loginWithGoogle(credential: string): Promise<TokenResponse> {
  return postJson<TokenResponse>('/auth/google', { credential }, PUBLIC_AUTH_REQUEST)
}

export function fetchCurrentUser(): Promise<AuthUser> {
  return getJson<AuthUser>('/auth/me')
}
