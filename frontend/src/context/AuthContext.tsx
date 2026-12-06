import {
  createContext,
  useCallback,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import {
  clearSessionTokens,
  getRefreshToken,
  rotateRefreshToken,
  setAuthFailureListener,
} from '../services/apiClient'
import { authService } from '../services/authService'
import type { LoginRequest, RegisterRequest, User } from '../types/api'

export interface AuthContextValue {
  user: User | null
  isAuthenticated: boolean
  isInitializing: boolean
  login: (payload: LoginRequest) => Promise<User>
  register: (payload: RegisterRequest) => Promise<User>
  logout: () => Promise<void>
  refreshUser: () => Promise<User | null>
  clearSession: () => void
}

export const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null)
  const [isInitializing, setIsInitializing] = useState(true)

  const clearSession = useCallback(() => {
    clearSessionTokens()
    setUser(null)
  }, [])

  useEffect(() => {
    setAuthFailureListener(() => {
      setUser(null)
    })
    return () => setAuthFailureListener(null)
  }, [])

  useEffect(() => {
    let cancelled = false

    async function hydrateSession() {
      const existingRefresh = getRefreshToken()
      if (!existingRefresh) {
        if (!cancelled) setIsInitializing(false)
        return
      }

      try {
        const newAccess = await rotateRefreshToken()
        if (newAccess) {
          const me = await authService.getMe()
          if (!cancelled) setUser(me)
        }
      } catch {
        clearSessionTokens()
        if (!cancelled) setUser(null)
      } finally {
        if (!cancelled) setIsInitializing(false)
      }
    }

    void hydrateSession()
    return () => {
      cancelled = true
    }
  }, [])

  const login = useCallback(async (payload: LoginRequest) => {
    const response = await authService.login(payload)
    setUser(response.user)
    return response.user
  }, [])

  const register = useCallback(async (payload: RegisterRequest) => {
    const response = await authService.register(payload)
    setUser(response.user)
    return response.user
  }, [])

  const logout = useCallback(async () => {
    try {
      await authService.logout()
    } finally {
      setUser(null)
    }
  }, [])

  const refreshUser = useCallback(async () => {
    try {
      const me = await authService.getMe()
      setUser(me)
      return me
    } catch {
      return null
    }
  }, [])

  const value = useMemo<AuthContextValue>(
    () => ({
      user,
      isAuthenticated: Boolean(user),
      isInitializing,
      login,
      register,
      logout,
      refreshUser,
      clearSession,
    }),
    [user, isInitializing, login, register, logout, refreshUser, clearSession],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
