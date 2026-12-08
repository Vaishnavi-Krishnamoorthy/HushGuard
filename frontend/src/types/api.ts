/**
 * HushGuard Frontend TypeScript Contracts
 * Aligned with backend/docs/api-contract.md on main.
 * Note: JSON property names from the API use snake_case.
 */

export type RiskLevel = 'NORMAL' | 'LOW' | 'ELEVATED' | 'HIGH' | 'CRITICAL'

export type EmergencyStatus = 'OPEN' | 'ACKNOWLEDGED' | 'RESOLVED' | 'CANCELLED'

export type NotificationStatus = 'QUEUED' | 'SENT' | 'DELIVERED' | 'FAILED' | 'DISABLED'

export type NotificationChannel = 'sms' | 'email' | 'push'

export type ConsentType =
  | 'AUDIO_EVIDENCE'
  | 'LIVE_LOCATION'
  | 'EMERGENCY_NOTIFICATIONS'
  | 'PRIVACY_ANALYTICS'

export type ConsentSource = 'mobile_app' | 'web'

export type WsScope = 'emergency' | 'location' | 'notifications'

export interface ApiErrorDetail {
  field?: string
  reason: string
}

export interface ApiErrorBody {
  code: string
  message: string
  details?: ApiErrorDetail[]
  request_id?: string
}

export interface ApiErrorEnvelope {
  error: ApiErrorBody
}

export interface PagedResponse<T> {
  items: T[]
  page: number
  page_size: number
  total: number
}

export interface User {
  id: string
  email: string
  email_verified: boolean
  display_name: string
  created_at: string
}

export interface AuthTokenResponse {
  access_token: string
  refresh_token: string
  token_type: 'Bearer' | string
  expires_in: number
  user: User
}

export interface RefreshTokenResponse {
  access_token: string
  refresh_token: string
  token_type: 'Bearer' | string
  expires_in: number
}

export interface RegisterRequest {
  email: string
  password: string
  display_name: string
}

export interface LoginRequest {
  email: string
  password: string
}

export interface WsTicketRequest {
  scope: WsScope
  resource_id?: string
}

export interface WsTicketResponse {
  ticket: string
  expires_at: string
}

export interface UserProfile {
  display_name: string
  phone_number_e164: string | null
  locale: string
  timezone: string
  updated_at: string
}

export interface UpdateProfileRequest {
  display_name?: string
  phone_number_e164?: string | null
  locale?: string
  timezone?: string
}

export interface DeleteAccountRequest {
  password: string
  confirmation: 'DELETE'
}

export interface DeleteAccountResponse {
  status: string
  requested_at: string
  purge_after: string
}

export interface TrustedContact {
  id: string
  display_name: string
  phone_number_e164: string | null
  email: string | null
  relationship: string | null
  notification_channels: NotificationChannel[]
  verified_channels: NotificationChannel[]
  created_at: string
}

export interface TrustedContactInput {
  display_name: string
  phone_number_e164?: string | null
  email?: string | null
  relationship?: string | null
  notification_channels: NotificationChannel[]
}

export interface Detection {
  timestamp: string
  classification: string
  confidence: number
  risk_score: number
  risk_level: RiskLevel
  events: string[]
  model_version: string
}

export interface LocationPoint {
  id?: string
  latitude: number
  longitude: number
  accuracy_m: number
  recorded_at: string
  maps_url?: string
}

export interface NotificationSummary {
  queued: number
  sent?: number
  delivered?: number
  disabled: number
  failed: number
}

export interface EmergencyEvent {
  id: string
  owner_id: string
  source: string
  source_event_id: string
  occurred_at: string
  status: EmergencyStatus
  detection: Detection
  location: LocationPoint | null
  created_at: string
  notification_summary: NotificationSummary
  acknowledged_at?: string | null
  resolved_at?: string | null
}

export interface CreateEmergencyRequest {
  source: string
  source_event_id: string
  occurred_at: string
  detection: Detection
  location?: {
    latitude: number
    longitude: number
    accuracy_m: number
    recorded_at: string
  } | null
  consent_record_id?: string
}

export interface AcknowledgeEmergencyResponse {
  event_id: string
  status: EmergencyStatus
  acknowledged_at: string
  acknowledged_by: {
    type: string
    contact_id?: string
    user_id?: string
  }
}

export interface LocationUpdateRequest {
  latitude: number
  longitude: number
  accuracy_m: number
  recorded_at: string
  event_id?: string
  sharing_session_id?: string
}

export interface LocationSharingStartRequest {
  event_id: string
  contact_ids: string[]
  expires_in_seconds: number
}

export interface LocationSharingSession {
  id: string
  event_id: string
  contact_ids: string[]
  started_at: string
  expires_at: string
  status: 'ACTIVE' | 'STOPPED' | string
  stopped_at?: string
}

export interface NotificationAttempt {
  attempted_at: string
  status: NotificationStatus
  provider: string
  provider_message_id: string | null
  error_code: string | null
}

export interface NotificationItem {
  id: string
  event_id: string
  channel: NotificationChannel
  status: NotificationStatus
  created_at: string
  updated_at: string
  attempts?: NotificationAttempt[]
}

export interface RegisterDeviceRequest {
  platform: 'ios' | 'android' | 'web'
  device_token: string
  device_id: string
}

export interface RegisterDeviceResponse {
  id: string
  platform: 'ios' | 'android' | 'web'
  active: boolean
  created_at: string
}

export interface PrivacySettings {
  audio_retention_days: number
  location_history_retention_days: number
  updated_at: string
}

export interface UpdatePrivacySettingsRequest {
  audio_retention_days: number
  location_history_retention_days: number
}

export interface ConsentRecord {
  id?: string
  consent_type: ConsentType
  granted: boolean
  policy_version: string
  recorded_at: string
  revoked_at: string | null
}

export interface GrantConsentRequest {
  consent_type: ConsentType
  granted: boolean
  policy_version: string
  source: ConsentSource
}

export interface GrantConsentResponse {
  id: string
  consent_type: ConsentType
  granted: boolean
  policy_version: string
  recorded_at: string
}

export interface EvidenceMetadata {
  id: string
  event_id: string
  content_type: string
  size_bytes: number
  duration_seconds: number
  captured_at: string
  expires_at: string
  encrypted: boolean
  created_at: string
}

export interface HealthResponse {
  status: string
}

export interface SystemStatusResponse {
  status: string
  database: string
  notifications: {
    sms: string
    push: string
    email: string
  }
  encryption: string
  version: string
}

export type PermissionStatusState = 'granted' | 'denied' | 'prompt' | 'unsupported' | 'unknown'

export interface EmailVerificationResponse {
  verified: boolean
  message: string
}

export interface VerificationEmailSentResponse {
  status: 'sent'
  message: string
}

export type WsServerMessage =
  | { type: 'pong' }
  | { type: 'emergency.updated'; event_id: string; status: EmergencyStatus }
  | {
      type: 'notification.updated'
      notification_id: string
      status: NotificationStatus
      updated_at?: string
    }
  | {
      type: 'location.updated'
      event_id: string
      latitude: number
      longitude: number
      accuracy_m: number
      recorded_at: string
      maps_url?: string
    }
