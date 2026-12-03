import { GoogleOAuthProvider } from '@react-oauth/google'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'

import { AppShell } from '@/components/AppShell'
import { googleClientId, isGoogleSignInConfigured } from '@/features/auth/authApi'
import { GuestOnly } from '@/features/auth/GuestOnly'
import { LoginPage } from '@/features/auth/LoginPage'
import { RequireAuth } from '@/features/auth/RequireAuth'

const queryClient = new QueryClient()

function GoogleProvider({ children }: { children: ReactNode }) {
  if (!isGoogleSignInConfigured) {
    return children
  }
  return <GoogleOAuthProvider clientId={googleClientId}>{children}</GoogleOAuthProvider>
}

function AppRoutes() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <GuestOnly>
            <LoginPage />
          </GuestOnly>
        }
      />
      <Route path="/register" element={<Navigate to="/login" replace />} />
      <Route
        path="/"
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <GoogleProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </GoogleProvider>
    </QueryClientProvider>
  )
}
