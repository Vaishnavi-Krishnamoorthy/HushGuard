import type { PagedResponse, TrustedContact, TrustedContactInput } from '../types/api'
import { apiClient } from './apiClient'

export const contactsService = {
  async listContacts(page = 1, pageSize = 25): Promise<PagedResponse<TrustedContact>> {
    const { data } = await apiClient.get<PagedResponse<TrustedContact>>('/api/v1/contacts', {
      params: { page, page_size: pageSize },
    })
    return data
  },

  async createContact(payload: TrustedContactInput): Promise<TrustedContact> {
    const { data } = await apiClient.post<TrustedContact>('/api/v1/contacts', payload)
    return data
  },

  async updateContact(contactId: string, payload: TrustedContactInput): Promise<TrustedContact> {
    const { data } = await apiClient.put<TrustedContact>(
      `/api/v1/contacts/${encodeURIComponent(contactId)}`,
      payload,
    )
    return data
  },

  async deleteContact(contactId: string): Promise<void> {
    await apiClient.delete(`/api/v1/contacts/${encodeURIComponent(contactId)}`)
  },
}
