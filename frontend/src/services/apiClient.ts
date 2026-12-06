import axios, { type AxiosError, type InternalAxiosRequestConfig } from 'axios'
import type { RefreshTokenResponse } from '../types/api'

const REFRESH_TOKEN_SESSION_KEY = 'hushguard.session.rt'

const rawBaseUrl = (import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() ?? ''
export const API_BASE_URL = rawBaseUrl.replace(/\/+$/, '')

let inMemoryAccessToken: string | null = null
let inMemoryRefreshToken: string | null = null
let activeRefreshPromise: Promise<string | null> | null = null
let authFailureListener: (() => void) | null = null

export function setAuthFailureListener(listener: (() => void) | null): void {
  authFailureListener = listener
}

export function getAccessToken(): string | null {
  return inMemoryAccessToken
}

export function getRefreshToken(): string | null {
  if (inMemoryRefreshToken) return inMemoryRefreshToken
  try {
    const stored = sessionStorage.getItem(REFRESH_TOKEN_SESSION_KEY)
    if (stored) {
      inMemoryRefreshToken = stored
      return stored
    }
  } catch {
    // sessionStorage unavailable in restricted environments
  }
  return null
}

export function setSessionTokens(accessToken: string, refreshToken: string): void {
  inMemoryAccessToken = accessToken
  inMemoryRefreshToken = refreshToken
  try {
    sessionStorage.setItem(REFRESH_TOKEN_SESSION_KEY, refreshToken)
  } catch {
    // Ignore storage errors; token stays in memory for this session
  }
}

export function clearSessionTokens(): void {
  inMemoryAccessToken = null
  inMemoryRefreshToken = null
  try {
    sessionStorage.removeItem(REFRESH_TOKEN_SESSION_KEY)
  } catch {
    // Ignore storage errors
  }
}

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
})

const refreshClient = axios.create({
  baseURL: API_BASE_URL,
  timeout: 15000,
  headers: {
    'Content-Type': 'application/json',
  },
})

export async function rotateRefreshToken(): Promise<string | null> {
  const refreshToken = getRefreshToken()
  if (!refreshToken) return null

  if (!activeRefreshPromise) {
    activeRefreshPromise = refreshClient
      .post<RefreshTokenResponse>('/api/v1/auth/refresh', {
        refresh_token: refreshToken,
      })
      .then((res) => {
        setSessionTokens(res.data.access_token, res.data.refresh_token)
        return res.data.access_token
      })
      .catch(() => {
        clearSessionTokens()
        authFailureListener?.()
        return null
      })
      .finally(() => {
        activeRefreshPromise = null
      })
  }

  return activeRefreshPromise
}

interface RetryableRequestConfig extends InternalAxiosRequestConfig {
  _retry?: boolean
}

apiClient.interceptors.request.use((config) => {
  const token = getAccessToken()
  if (token && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const originalRequest = error.config as RetryableRequestConfig | undefined
    const status = error.response?.status

    if (
      status === 401 &&
      originalRequest &&
      !originalRequest._retry &&
      !originalRequest.url?.includes('/api/v1/auth/login') &&
      !originalRequest.url?.includes('/api/v1/auth/register') &&
      !originalRequest.url?.includes('/api/v1/auth/refresh')
    ) {
      originalRequest._retry = true
      const newAccessToken = await rotateRefreshToken()
      if (newAccessToken) {
        originalRequest.headers.Authorization = `Bearer ${newAccessToken}`
        return apiClient(originalRequest)
      }
    }

    return Promise.reject(error)
  },
)
