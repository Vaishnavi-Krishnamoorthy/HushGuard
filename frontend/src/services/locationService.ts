import type {
  LocationPoint,
  LocationSharingSession,
  LocationSharingStartRequest,
  LocationUpdateRequest,
  PagedResponse,
} from '../types/api'
import { apiClient } from './apiClient'

export interface LocationHistoryParams {
  from?: string
  to?: string
  event_id?: string
  page?: number
  page_size?: number
}

export const locationService = {
  async reportLocation(payload: LocationUpdateRequest): Promise<LocationPoint> {
    const { data } = await apiClient.post<LocationPoint>('/api/v1/location', payload)
    return data
  },

  async getCurrentLocation(eventId?: string): Promise<LocationPoint | null> {
    const { data } = await apiClient.get<LocationPoint | { location: null }>(
      '/api/v1/location/current',
      {
        params: eventId ? { event_id: eventId } : undefined,
      },
    )
    if ('location' in data && data.location === null) {
      return null
    }
    return data as LocationPoint
  },

  async getLocationHistory(
    params: LocationHistoryParams = {},
  ): Promise<PagedResponse<LocationPoint>> {
    const { data } = await apiClient.get<PagedResponse<LocationPoint>>(
      '/api/v1/location/history',
      { params },
    )
    return data
  },

  async startLocationSharing(
    payload: LocationSharingStartRequest,
  ): Promise<LocationSharingSession> {
    const { data } = await apiClient.post<LocationSharingSession>(
      '/api/v1/location/sharing/start',
      payload,
    )
    return data
  },

  async stopLocationSharing(sessionId: string): Promise<LocationSharingSession> {
    const { data } = await apiClient.post<LocationSharingSession>('/api/v1/location/sharing/stop', {
      session_id: sessionId,
    })
    return data
  },
}
