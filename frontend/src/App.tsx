import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { lazy, Suspense, type ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'

import { AppShell } from '@/components/AppShell'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { LoadingRegion, SkeletonText } from '@/components/kit/Skeleton'
import { AuroraBackground } from '@/components/layout/AuroraBackground'
import { Toaster } from '@/components/ui/sonner'
import { useApplyTheme } from '@/hooks/useResolvedTheme'
import { TooltipProvider } from '@/components/ui/tooltip'
import { ChatPage } from '@/features/chat/ChatPage'
import { GuestOnly } from '@/features/auth/GuestOnly'
import { RequireAuth } from '@/features/auth/RequireAuth'

const queryClient = new QueryClient()

const UiKitPage = lazy(() => import('@/features/ui-kit/UiKitPage'))
const LoginPage = lazy(() => import('@/features/auth/LoginPage').then((module) => ({ default: module.LoginPage })))
const DocumentsPage = lazy(() =>
  import('@/features/documents/DocumentsPage').then((module) => ({ default: module.DocumentsPage })),
)
const SettingsPage = lazy(() =>
  import('@/features/settings/SettingsPage').then((module) => ({ default: module.SettingsPage })),
)

function PageFallback() {
  return (
    <LoadingRegion label="Loading page" className="mx-auto w-full max-w-3xl px-6 py-10">
      <SkeletonText lines={4} />
    </LoadingRegion>
  )
}

function LazyPage({ children }: { children: ReactNode }) {
  return <Suspense fallback={<PageFallback />}>{children}</Suspense>
}

function AppRoutes() {
  return (
    <Routes>
      <Route
        path="/login"
        element={
          <GuestOnly>
            <LazyPage>
              <LoginPage />
            </LazyPage>
          </GuestOnly>
        }
      />
      <Route path="/register" element={<Navigate to="/login" replace />} />
      <Route
        path="/ui-kit"
        element={
          <Suspense fallback={<PageFallback />}>
            <UiKitPage />
          </Suspense>
        }
      />
      <Route
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        <Route index element={<ChatPage />} />
        <Route path="c/:threadId" element={<ChatPage />} />
        <Route
          path="documents"
          element={
            <LazyPage>
              <DocumentsPage />
            </LazyPage>
          }
        />
        <Route
          path="settings"
          element={
            <LazyPage>
              <SettingsPage />
            </LazyPage>
          }
        />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}

export default function App() {
  useApplyTheme()
  return (
    <QueryClientProvider client={queryClient}>
      <TooltipProvider delayDuration={250}>
        <AuroraBackground />
        <ErrorBoundary variant="page">
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </ErrorBoundary>
        <Toaster position="bottom-right" visibleToasts={3} closeButton />
      </TooltipProvider>
    </QueryClientProvider>
  )
}
