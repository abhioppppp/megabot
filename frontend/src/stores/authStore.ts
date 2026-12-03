import { create } from 'zustand'
import { createJSONStorage, persist } from 'zustand/middleware'

export interface AuthUser {
  id: string
  email: string
  display_name: string | null
  avatar_url: string | null
  created_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: 'bearer'
  user: AuthUser
}

interface AuthState {
  token: string | null
  user: AuthUser | null
  setSession: (session: TokenResponse) => void
  setUser: (user: AuthUser) => void
  logout: () => void
}

const AUTH_STORAGE_KEY = 'megabot-auth'

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      setSession: (session) => set({ token: session.access_token, user: session.user }),
      setUser: (user) => set({ user }),
      logout: () => set({ token: null, user: null }),
    }),
    {
      name: AUTH_STORAGE_KEY,
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ token: state.token, user: state.user }),
    },
  ),
)
