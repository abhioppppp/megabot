import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router'

import { ApiError } from '@/lib/api'
import { useAuthStore, type TokenResponse } from '@/stores/authStore'

interface RedirectState {
  from?: string
}

const GENERIC_ERROR_MESSAGE = 'Something went wrong. Check that the API is running and try again.'

function describeError(error: unknown): string {
  return error instanceof ApiError ? error.message : GENERIC_ERROR_MESSAGE
}

export function useAuthSubmit() {
  const setSession = useAuthStore((state) => state.setSession)
  const navigate = useNavigate()
  const location = useLocation()
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [isSubmitting, setIsSubmitting] = useState(false)

  const redirectTarget = (location.state as RedirectState | null)?.from ?? '/'

  async function submit(request: () => Promise<TokenResponse>): Promise<void> {
    setIsSubmitting(true)
    setErrorMessage(null)
    try {
      setSession(await request())
      navigate(redirectTarget, { replace: true })
    } catch (error) {
      setErrorMessage(describeError(error))
    } finally {
      setIsSubmitting(false)
    }
  }

  return { submit, errorMessage, setErrorMessage, isSubmitting }
}
