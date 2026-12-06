import type {
  NotificationItem,
  NotificationStatus,
  PagedResponse,
  RegisterDeviceRequest,
  RegisterDeviceResponse,
} from '../types/api'
import { apiClient } from './apiClient'

export interface ListNotificationsParams {
  status?: NotificationStatus
  since?: string
  page?: number
  page_size?: number
}

export const notificationService = {
  async listNotifications(
    params: ListNotificationsParams = {},
  ): Promise<PagedResponse<NotificationItem>> {
    const { data } = await apiClient.get<PagedResponse<NotificationItem>>(
      '/api/v1/notifications',
      { params },
    )
    return data
  },

  async getNotification(notificationId: string): Promise<NotificationItem> {
    const { data } = await apiClient.get<NotificationItem>(
      `/api/v1/notifications/${encodeURIComponent(notificationId)}`,
    )
    return data
  },

  async registerDevice(payload: RegisterDeviceRequest): Promise<RegisterDeviceResponse> {
    const { data } = await apiClient.post<RegisterDeviceResponse>(
      '/api/v1/notifications/register-device',
      payload,
    )
    return data
  },

  async sendTestNotification(
    deviceRegistrationId: string,
  ): Promise<{ status: string; notification_id: string }> {
    const { data } = await apiClient.post<{ status: string; notification_id: string }>(
      '/api/v1/notifications/test',
      { device_registration_id: deviceRegistrationId },
    )
    return data
  },
}
