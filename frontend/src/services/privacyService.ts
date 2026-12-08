import type {
  ConsentRecord,
  GrantConsentRequest,
  GrantConsentResponse,
  PrivacySettings,
  UpdatePrivacySettingsRequest,
} from '../types/api'
import { apiClient } from './apiClient'

export const privacyService = {
  async getSettings(): Promise<PrivacySettings> {
    const { data } = await apiClient.get<PrivacySettings>('/api/v1/privacy/settings')
    return data
  },

  async updateSettings(payload: UpdatePrivacySettingsRequest): Promise<PrivacySettings> {
    const { data } = await apiClient.put<PrivacySettings>('/api/v1/privacy/settings', payload)
    return data
  },

  async getConsents(): Promise<{ items: ConsentRecord[] }> {
    const { data } = await apiClient.get<{ items: ConsentRecord[] }>('/api/v1/privacy/consent')
    return data
  },

  async setConsent(payload: GrantConsentRequest): Promise<GrantConsentResponse> {
    const { data } = await apiClient.post<GrantConsentResponse>('/api/v1/privacy/consent', payload)
    return data
  },
}
