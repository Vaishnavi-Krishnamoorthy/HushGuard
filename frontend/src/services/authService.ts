import type {
  AuthTokenResponse,
  LoginRequest,
  ProvisionalVerificationResponse,
  RegisterRequest,
  User,
  WsTicketRequest,
  WsTicketResponse,
} from '../types/api'
import { apiClient, clearSessionTokens, getRefreshToken, setSessionTokens } from './apiClient'

export const authService = {
  async register(payload: RegisterRequest): Promise<AuthTokenResponse> {
    const { data } = await apiClient.post<AuthTokenResponse>('/api/v1/auth/register', payload)
    setSessionTokens(data.access_token, data.refresh_token)
    return data
  },

  async login(payload: LoginRequest): Promise<AuthTokenResponse> {
    const { data } = await apiClient.post<AuthTokenResponse>('/api/v1/auth/login', payload)
    setSessionTokens(data.access_token, data.refresh_token)
    return data
  },

  async logout(): Promise<void> {
    const refreshToken = getRefreshToken()
    try {
      if (refreshToken) {
        await apiClient.post('/api/v1/auth/logout', { refresh_token: refreshToken })
      }
    } finally {
      clearSessionTokens()
    }
  },

  async getMe(): Promise<User> {
    const { data } = await apiClient.get<User>('/api/v1/auth/me')
    return data
  },

  async issueWsTicket(payload: WsTicketRequest): Promise<WsTicketResponse> {
    const { data } = await apiClient.post<WsTicketResponse>('/api/v1/auth/ws-ticket', payload)
    return data
  },

  /**
   * Provisional email verification endpoints:
   * backend/docs/api-contract.md v1.0 exposes `email_verified` on User,
   * while dedicated verification endpoints await backend v1.1 publication.
   */
  async verifyEmail(token: string): Promise<ProvisionalVerificationResponse> {
    const { data } = await apiClient.post<ProvisionalVerificationResponse>(
      '/api/v1/auth/verify-email',
      { token },
    )
    return data
  },

  async resendVerificationEmail(): Promise<{ status?: string; message?: string }> {
    const { data } = await apiClient.post<{ status?: string; message?: string }>(
      '/api/v1/auth/resend-verification',
    )
    return data
  },
}
