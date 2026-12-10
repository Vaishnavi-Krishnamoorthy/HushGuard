package com.hushguard.android.data.api

import okhttp3.ResponseBody
import retrofit2.Response
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path
import retrofit2.http.Query

interface HushGuardApi {
    @POST("api/v1/auth/register") suspend fun register(@Body body: RegisterRequest): AuthTokenResponse
    @POST("api/v1/auth/login") suspend fun login(@Body body: LoginRequest): AuthTokenResponse
    @POST("api/v1/auth/logout") suspend fun logout(@Body body: LogoutRequest): Response<Unit>
    @POST("api/v1/auth/verify-email") suspend fun verifyEmail(@Body body: VerifyEmailRequest): VerificationResponse
    @POST("api/v1/auth/resend-verification") suspend fun resendVerification(): ResendVerificationResponse
    @GET("api/v1/auth/me") suspend fun me(): UserDto

    @GET("api/v1/users/me") suspend fun profile(): ProfileDto
    @PUT("api/v1/users/me") suspend fun updateProfile(@Body body: ProfileUpdateRequest): ProfileDto

    @GET("api/v1/contacts") suspend fun contacts(@Query("page") page: Int = 1, @Query("page_size") pageSize: Int = 100): PagedResponse<ContactDto>
    @POST("api/v1/contacts") suspend fun createContact(@Body body: ContactRequest): ContactDto
    @PUT("api/v1/contacts/{id}") suspend fun updateContact(@Path("id") id: String, @Body body: ContactRequest): ContactDto
    @DELETE("api/v1/contacts/{id}") suspend fun deleteContact(@Path("id") id: String): Response<Unit>
    @POST("api/v1/contacts/{id}/verification-challenge") suspend fun sendContactChallenge(@Path("id") id: String, @Body body: Map<String, String>): Map<String, String>
    @POST("api/v1/contacts/{id}/verify") suspend fun verifyContact(@Path("id") id: String, @Body body: Map<String, String>): ContactDto

    @GET("api/v1/emergencies") suspend fun emergencies(@Query("page") page: Int = 1, @Query("page_size") pageSize: Int = 100): PagedResponse<EmergencyDto>
    @GET("api/v1/emergencies/{id}") suspend fun emergency(@Path("id") id: String): EmergencyDto
    @POST("api/v1/emergencies") suspend fun createEmergency(@Header("Idempotency-Key") key: String, @Body body: EmergencyCreateRequest): EmergencyDto
    @PATCH("api/v1/emergencies/{id}/status") suspend fun cancelEmergency(@Path("id") id: String, @Body body: CancelEmergencyRequest): EmergencyDto
    @POST("api/v1/emergencies/{id}/resolve") suspend fun resolveEmergency(@Path("id") id: String, @Body body: ResolveEmergencyRequest): EmergencyDto

    @POST("api/v1/location") suspend fun reportLocation(@Body body: CoordinateDto): LocationPointDto
    @GET("api/v1/location/current") suspend fun currentLocation(@Query("event_id") eventId: String? = null): Response<ResponseBody>
    @POST("api/v1/location/sharing/start") suspend fun startLocationSharing(@Body body: LocationShareStartRequest): LocationSharingDto
    @POST("api/v1/location/sharing/stop") suspend fun stopLocationSharing(@Body body: LocationShareStopRequest): LocationSharingDto

    @GET("api/v1/privacy/consent") suspend fun consents(): ConsentListDto
    @POST("api/v1/privacy/consent") suspend fun setConsent(@Body body: ConsentRequest): ConsentDto
    @GET("api/v1/privacy/settings") suspend fun privacySettings(): PrivacySettingsDto
    @PUT("api/v1/privacy/settings") suspend fun updatePrivacySettings(@Body body: PrivacySettingsRequest): PrivacySettingsDto

    @POST("api/v1/notifications/register-device") suspend fun registerDevice(@Body body: DeviceRegistrationRequest): Map<String, String>
    @GET("api/v1/notifications") suspend fun notifications(@Query("page") page: Int = 1, @Query("page_size") pageSize: Int = 50): PagedResponse<Map<String, Any?>>
    @POST("api/v1/auth/ws-ticket") suspend fun wsTicket(@Body body: WsTicketRequest): WsTicketResponse
}
