package com.hushguard.android.data.api

import com.google.gson.annotations.SerializedName

data class UserDto(
    @SerializedName("id") val id: String,
    @SerializedName("email") val email: String,
    @SerializedName("email_verified") val emailVerified: Boolean,
    @SerializedName("display_name") val displayName: String,
    @SerializedName("created_at") val createdAt: String,
)

data class AuthTokenResponse(
    @SerializedName("access_token") val accessToken: String,
    @SerializedName("refresh_token") val refreshToken: String,
    @SerializedName("token_type") val tokenType: String,
    @SerializedName("expires_in") val expiresIn: Int,
    @SerializedName("user") val user: UserDto? = null,
    @SerializedName("verification_email_status") val verificationEmailStatus: String? = null,
    @SerializedName("verification_email_message") val verificationEmailMessage: String? = null,
)

data class RegisterRequest(val email: String, val password: String, @SerializedName("display_name") val displayName: String)
data class LoginRequest(val email: String, val password: String)
data class RefreshRequest(@SerializedName("refresh_token") val refreshToken: String)
data class LogoutRequest(@SerializedName("refresh_token") val refreshToken: String)
data class VerifyEmailRequest(val token: String)
data class VerificationResponse(val verified: Boolean, val message: String)
data class ResendVerificationResponse(val status: String, val message: String)

data class ProfileDto(
    @SerializedName("display_name") val displayName: String,
    @SerializedName("phone_number_e164") val phoneNumberE164: String? = null,
    val locale: String? = null,
    val timezone: String? = null,
    @SerializedName("updated_at") val updatedAt: String? = null,
)

data class ProfileUpdateRequest(
    @SerializedName("display_name") val displayName: String? = null,
    @SerializedName("phone_number_e164") val phoneNumberE164: String? = null,
    val locale: String? = null,
    val timezone: String? = null,
)

data class ContactDto(
    val id: String,
    @SerializedName("display_name") val displayName: String,
    @SerializedName("phone_number_e164") val phoneNumberE164: String? = null,
    val email: String? = null,
    val relationship: String? = null,
    @SerializedName("notification_channels") val notificationChannels: List<String> = emptyList(),
    @SerializedName("verified_channels") val verifiedChannels: List<String> = emptyList(),
    @SerializedName("created_at") val createdAt: String? = null,
)

data class ContactRequest(
    @SerializedName("display_name") val displayName: String,
    @SerializedName("phone_number_e164") val phoneNumberE164: String? = null,
    val email: String? = null,
    val relationship: String? = null,
    @SerializedName("notification_channels") val notificationChannels: List<String>,
)

data class PagedResponse<T>(
    val items: List<T> = emptyList(),
    val page: Int = 1,
    @SerializedName("page_size") val pageSize: Int = 25,
    val total: Int = 0,
)

data class DetectionDto(
    val timestamp: String,
    val classification: String,
    val confidence: Float,
    @SerializedName("risk_score") val riskScore: Float,
    @SerializedName("risk_level") val riskLevel: String,
    val events: List<String>,
    @SerializedName("model_version") val modelVersion: String,
)

data class CoordinateDto(
    val latitude: Double,
    val longitude: Double,
    @SerializedName("accuracy_m") val accuracyM: Float,
    @SerializedName("recorded_at") val recordedAt: String,
    @SerializedName("event_id") val eventId: String? = null,
    @SerializedName("sharing_session_id") val sharingSessionId: String? = null,
)

data class EmergencyCreateRequest(
    val source: String = "mobile_app",
    @SerializedName("source_event_id") val sourceEventId: String,
    @SerializedName("occurred_at") val occurredAt: String,
    val detection: DetectionDto,
    val location: CoordinateDto? = null,
    @SerializedName("consent_record_id") val consentRecordId: String? = null,
)

data class EmergencyDto(
    val id: String,
    @SerializedName("owner_id") val ownerId: String? = null,
    val source: String,
    @SerializedName("source_event_id") val sourceEventId: String? = null,
    @SerializedName("occurred_at") val occurredAt: String,
    val status: String,
    val detection: DetectionDto,
    val location: LocationPointDto? = null,
    @SerializedName("created_at") val createdAt: String,
)

data class ResolveEmergencyRequest(val resolution: String, val reason: String)
data class CancelEmergencyRequest(val status: String = "CANCELLED", val reason: String)

data class LocationPointDto(
    val id: String,
    val latitude: Double,
    val longitude: Double,
    @SerializedName("accuracy_m") val accuracyM: Float,
    @SerializedName("recorded_at") val recordedAt: String,
    @SerializedName("maps_url") val mapsUrl: String,
)

data class LocationShareStartRequest(
    @SerializedName("event_id") val eventId: String,
    @SerializedName("contact_ids") val contactIds: List<String>,
    @SerializedName("expires_in_seconds") val expiresInSeconds: Int,
)

data class LocationShareStopRequest(@SerializedName("session_id") val sessionId: String)
data class LocationSharingDto(
    val id: String,
    @SerializedName("event_id") val eventId: String? = null,
    @SerializedName("contact_ids") val contactIds: List<String> = emptyList(),
    val status: String,
    @SerializedName("expires_at") val expiresAt: String? = null,
)

data class ConsentDto(
    val id: String? = null,
    @SerializedName("consent_type") val consentType: String,
    val granted: Boolean,
    @SerializedName("policy_version") val policyVersion: String,
    @SerializedName("recorded_at") val recordedAt: String? = null,
)

data class ConsentListDto(val items: List<ConsentDto> = emptyList())
data class ConsentRequest(
    @SerializedName("consent_type") val consentType: String,
    val granted: Boolean,
    @SerializedName("policy_version") val policyVersion: String = "1.0",
    val source: String = "mobile_app",
)

data class PrivacySettingsDto(
    @SerializedName("audio_retention_days") val audioRetentionDays: Int,
    @SerializedName("location_history_retention_days") val locationHistoryRetentionDays: Int,
    @SerializedName("updated_at") val updatedAt: String? = null,
)

data class PrivacySettingsRequest(
    @SerializedName("audio_retention_days") val audioRetentionDays: Int,
    @SerializedName("location_history_retention_days") val locationHistoryRetentionDays: Int,
)

data class DeviceRegistrationRequest(
    val platform: String = "android",
    @SerializedName("device_token") val deviceToken: String,
    @SerializedName("device_id") val deviceId: String,
)

data class WsTicketRequest(val scope: String, @SerializedName("resource_id") val resourceId: String? = null)
data class WsTicketResponse(val ticket: String, @SerializedName("expires_at") val expiresAt: String)

data class ApiErrorEnvelope(val detail: ApiError? = null, val error: ApiError? = null)
data class ApiError(val code: String? = null, val message: String? = null)
