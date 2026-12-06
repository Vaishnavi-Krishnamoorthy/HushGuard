import type {
  DeleteAccountRequest,
  DeleteAccountResponse,
  UpdateProfileRequest,
  UserProfile,
} from '../types/api'
import { apiClient } from './apiClient'

export const userService = {
  async getProfile(): Promise<UserProfile> {
    const { data } = await apiClient.get<UserProfile>('/api/v1/users/me')
    return data
  },

  async updateProfile(payload: UpdateProfileRequest): Promise<UserProfile> {
    const { data } = await apiClient.put<UserProfile>('/api/v1/users/me', payload)
    return data
  },

  async deleteAccount(payload: DeleteAccountRequest): Promise<DeleteAccountResponse> {
    const { data } = await apiClient.delete<DeleteAccountResponse>('/api/v1/users/me', {
      data: payload,
    })
    return data
  },
}
