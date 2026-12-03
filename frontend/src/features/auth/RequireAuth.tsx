import { useQuery } from '@tanstack/react-query'
import { useEffect, type ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router'

import { fetchCurrentUser } from '@/features/auth/authApi'
import { useAuthStore } from '@/stores/authStore'

interface RequireAuthProps {
  children: ReactNode
}

function useVerifiedUser(token: string | null) {
  const setUser = useAuthStore((state) => state.setUser)
  const query = useQuery({
    queryKey: ['auth', 'me', token],
    queryFn: fetchCurrentUser,
    enabled: token !== null,
    retry: false,
    staleTime: Infinity,
  })

  useEffect(() => {
    if (query.data !== undefined) {
      setUser(query.data)
    }
  }, [query.data, setUser])
}

export function RequireAuth({ children }: RequireAuthProps) {
  const token = useAuthStore((state) => state.token)
  const location = useLocation()
  useVerifiedUser(token)

  if (token === null) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }
  return children
}
