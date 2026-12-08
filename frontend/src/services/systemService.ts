import type { HealthResponse, SystemStatusResponse } from '../types/api'
import { apiClient } from './apiClient'

export const systemService = {
  async checkHealth(): Promise<HealthResponse> {
    const { data } = await apiClient.get<HealthResponse>('/health')
    return data
  },

  async getSystemStatus(): Promise<SystemStatusResponse> {
    const { data } = await apiClient.get<SystemStatusResponse>('/api/v1/system/status')
    return data
  },
}
