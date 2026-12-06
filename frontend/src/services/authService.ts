import type {
  AuthTokenResponse,
  LoginRequest,
  EmailVerificationResponse,
  RegisterRequest,
  User,
  VerificationEmailSentResponse,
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

  async verifyEmail(token: string): Promise<EmailVerificationResponse> {
    const { data } = await apiClient.post<EmailVerificationResponse>(
      '/api/v1/auth/verify-email',
      { token },
    )
    return data
  },

  async resendVerificationEmail(): Promise<VerificationEmailSentResponse> {
    const { data } = await apiClient.post<VerificationEmailSentResponse>(
      '/api/v1/auth/resend-verification',
    )
    return data
  },
}
