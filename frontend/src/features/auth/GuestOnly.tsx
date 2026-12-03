import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'

import { useAuthStore } from '@/stores/authStore'

interface GuestOnlyProps {
  children: ReactNode
}

interface RedirectState {
  from?: string
}

export function GuestOnly({ children }: GuestOnlyProps) {
  const token = useAuthStore((state) => state.token)
  const location = useLocation()
  if (token !== null) {
    const target = (location.state as RedirectState | null)?.from ?? '/'
    return <Navigate to={target} replace />
  }
  return children
}
