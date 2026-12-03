import { GoogleLogin } from '@react-oauth/google'

import { isGoogleSignInConfigured, loginWithGoogle } from '@/features/auth/authApi'
import type { TokenResponse } from '@/stores/authStore'

interface GoogleButtonProps {
  onSubmit: (request: () => Promise<TokenResponse>) => Promise<void>
  onError: (message: string) => void
}

const GOOGLE_FAILURE_MESSAGE = 'Google sign-in did not complete. Please try again.'
const MISSING_CONFIGURATION_MESSAGE =
  'Google sign-in is not configured. Set VITE_GOOGLE_CLIENT_ID in .env and restart the dev server.'

export function GoogleButton({ onSubmit, onError }: GoogleButtonProps) {
  if (!isGoogleSignInConfigured) {
    return <p className="text-center text-sm text-destructive">{MISSING_CONFIGURATION_MESSAGE}</p>
  }

  return (
    <div className="flex justify-center">
      <GoogleLogin
        text="continue_with"
        size="large"
        width="320"
        onSuccess={(response) => {
          const credential = response.credential
          if (credential === undefined) {
            onError(GOOGLE_FAILURE_MESSAGE)
            return
          }
          void onSubmit(() => loginWithGoogle(credential))
        }}
        onError={() => onError(GOOGLE_FAILURE_MESSAGE)}
      />
    </div>
  )
}
