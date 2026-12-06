import type {
  AcknowledgeEmergencyResponse,
  CreateEmergencyRequest,
  EmergencyEvent,
  EmergencyStatus,
  PagedResponse,
  RiskLevel,
} from '../types/api'
import { createClientUuid } from '../utils/formatters'
import { apiClient } from './apiClient'

export interface ListEmergenciesParams {
  status?: EmergencyStatus
  risk_level?: RiskLevel
  from?: string
  to?: string
  page?: number
  page_size?: number
}

export const emergencyService = {
  async listEmergencies(params: ListEmergenciesParams = {}): Promise<PagedResponse<EmergencyEvent>> {
    const { data } = await apiClient.get<PagedResponse<EmergencyEvent>>('/api/v1/emergencies', {
      params,
    })
    return data
  },

  async getEmergency(eventId: string): Promise<EmergencyEvent> {
    const { data } = await apiClient.get<EmergencyEvent>(
      `/api/v1/emergencies/${encodeURIComponent(eventId)}`,
    )
    return data
  },

  async createEmergency(
    payload: CreateEmergencyRequest,
    idempotencyKey = createClientUuid(),
  ): Promise<EmergencyEvent> {
    const { data } = await apiClient.post<EmergencyEvent>('/api/v1/emergencies', payload, {
      headers: {
        'Idempotency-Key': idempotencyKey,
      },
    })
    return data
  },

  async cancelEmergency(eventId: string, reason: string): Promise<EmergencyEvent> {
    const { data } = await apiClient.patch<EmergencyEvent>(
      `/api/v1/emergencies/${encodeURIComponent(eventId)}/status`,
      { status: 'CANCELLED', reason },
    )
    return data
  },

  async acknowledgeEmergency(
    eventId: string,
    message?: string,
  ): Promise<AcknowledgeEmergencyResponse> {
    const { data } = await apiClient.post<AcknowledgeEmergencyResponse>(
      `/api/v1/emergencies/${encodeURIComponent(eventId)}/acknowledge`,
      message ? { message } : {},
    )
    return data
  },

  async resolveEmergency(
    eventId: string,
    resolution: 'RESOLVED' | 'CANCELLED',
    reason: string,
  ): Promise<EmergencyEvent> {
    const { data } = await apiClient.post<EmergencyEvent>(
      `/api/v1/emergencies/${encodeURIComponent(eventId)}/resolve`,
      { resolution, reason },
    )
    return data
  },
}
