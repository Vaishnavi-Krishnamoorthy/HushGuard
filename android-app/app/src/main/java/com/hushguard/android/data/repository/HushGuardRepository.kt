package com.hushguard.android.data.repository

import com.google.gson.Gson
import com.google.gson.JsonParser
import com.hushguard.android.ai.SecretPhrasePolicy
import com.hushguard.android.data.api.AuthTokenResponse
import com.hushguard.android.data.api.CancelEmergencyRequest
import com.hushguard.android.data.api.ConsentDto
import com.hushguard.android.data.api.ConsentRequest
import com.hushguard.android.data.api.ContactDto
import com.hushguard.android.data.api.ContactRequest
import com.hushguard.android.data.api.CoordinateDto
import com.hushguard.android.data.api.DetectionDto
import com.hushguard.android.data.api.DeviceRegistrationRequest
import com.hushguard.android.data.api.EmergencyCreateRequest
import com.hushguard.android.data.api.EmergencyDto
import com.hushguard.android.data.api.HushGuardApi
import com.hushguard.android.data.api.LocationPointDto
import com.hushguard.android.data.api.LocationShareStartRequest
import com.hushguard.android.data.api.LocationShareStopRequest
import com.hushguard.android.data.api.LocationSharingDto
import com.hushguard.android.data.api.LoginRequest
import com.hushguard.android.data.api.PagedResponse
import com.hushguard.android.data.api.PrivacySettingsDto
import com.hushguard.android.data.api.PrivacySettingsRequest
import com.hushguard.android.data.api.ProfileDto
import com.hushguard.android.data.api.ProfileUpdateRequest
import com.hushguard.android.data.api.RegisterRequest
import com.hushguard.android.data.api.ResolveEmergencyRequest
import com.hushguard.android.data.api.UserDto
import com.hushguard.android.data.api.VerifyEmailRequest
import com.hushguard.android.data.api.VerificationResponse
import com.hushguard.android.data.api.ResendVerificationResponse
import com.hushguard.android.data.local.AppSettingEntity
import com.hushguard.android.data.local.CachedContactEntity
import com.hushguard.android.data.local.CachedEmergencyEntity
import com.hushguard.android.data.local.LocalDao
import com.hushguard.android.data.local.SessionMetadataEntity
import com.hushguard.android.data.security.SecureStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import retrofit2.HttpException
import java.time.Instant
import java.util.UUID

class HushGuardRepository(
    private val api: HushGuardApi,
    private val dao: LocalDao,
    private val secureStore: SecureStore,
) {
    private val gson = Gson()
    private val secretSosState by lazy { MutableStateFlow(readSecretSosSettings()) }

    data class RegistrationResult(val user: UserDto, val verificationEmailStatus: String?, val verificationEmailMessage: String?)

    data class SecretSosSettings(
        val enabled: Boolean,
        val configuredPhrase: String?,
    ) {
        val phraseConfigured: Boolean get() = !configuredPhrase.isNullOrBlank()
        val wordCount: Int get() = configuredPhrase?.split(' ')?.count { it.isNotBlank() } ?: 0
        val isArmed: Boolean get() = enabled && phraseConfigured
    }

    suspend fun register(email: String, password: String, displayName: String): RegistrationResult {
        val result = api.register(RegisterRequest(email.trim(), password, displayName.trim()))
        saveSession(result)
        val user = result.user ?: fetchAndSaveUser()
        return RegistrationResult(user, result.verificationEmailStatus, result.verificationEmailMessage)
    }

    suspend fun login(email: String, password: String): UserDto {
        val result = api.login(LoginRequest(email.trim(), password))
        saveSession(result)
        return result.user ?: fetchAndSaveUser()
    }

    suspend fun currentUser(): UserDto = fetchAndSaveUser()
    suspend fun verifyEmail(token: String): VerificationResponse = api.verifyEmail(VerifyEmailRequest(token.trim()))
    suspend fun resendVerification(): ResendVerificationResponse = api.resendVerification()
    suspend fun profile(): ProfileDto = api.profile()
    suspend fun updateProfile(displayName: String, phone: String?): ProfileDto =
        api.updateProfile(ProfileUpdateRequest(displayName.trim(), phone?.trim()?.takeIf(String::isNotEmpty)))

    suspend fun logout() {
        val refresh = secureStore.get(SecureStore.REFRESH_TOKEN)
        try {
            if (!refresh.isNullOrBlank()) api.logout(com.hushguard.android.data.api.LogoutRequest(refresh))
        } finally {
            secureStore.clearSession()
            dao.clearSessionMetadata()
            dao.clearContacts()
            dao.clearEmergencies()
        }
    }

    suspend fun listContacts(): PagedResponse<ContactDto> {
        return try {
            api.contacts().also { response -> dao.upsertContacts(response.items.map(::toCachedContact)) }
        } catch (error: Exception) {
            val cached = dao.observeContactsSnapshot()
            if (cached.isEmpty()) throw error
            PagedResponse(items = cached.map(::fromCachedContact), total = cached.size)
        }
    }

    fun observeContacts(): Flow<List<ContactDto>> = dao.observeContacts().map { rows -> rows.map(::fromCachedContact) }

    suspend fun saveContact(request: ContactRequest, id: String? = null): ContactDto {
        val saved = if (id == null) api.createContact(request) else api.updateContact(id, request)
        dao.upsertContacts(listOf(toCachedContact(saved)))
        return saved
    }

    suspend fun deleteContact(id: String) {
        api.deleteContact(id)
        dao.deleteContact(id)
    }

    suspend fun sendContactChallenge(id: String, channel: String) = api.sendContactChallenge(id, mapOf("channel" to channel))
    suspend fun verifyContact(id: String, channel: String, code: String): ContactDto {
        val contact = api.verifyContact(id, mapOf("channel" to channel, "code" to code))
        dao.upsertContacts(listOf(toCachedContact(contact)))
        return contact
    }

    suspend fun listEmergencies(): PagedResponse<EmergencyDto> {
        return try {
            api.emergencies().also { response -> dao.upsertEmergencies(response.items.map(::toCachedEmergency)) }
        } catch (error: Exception) {
            val cached = dao.observeEmergenciesSnapshot()
            if (cached.isEmpty()) throw error
            PagedResponse(items = cached.map(::fromCachedEmergency), total = cached.size)
        }
    }

    fun observeEmergencies(): Flow<List<EmergencyDto>> = dao.observeEmergencies().map { it.map(::fromCachedEmergency) }

    suspend fun createAiEmergency(detection: DetectionDto, location: CoordinateDto?): EmergencyDto {
        val now = Instant.now().toString()
        val request = EmergencyCreateRequest(
            sourceEventId = UUID.randomUUID().toString(),
            occurredAt = now,
            detection = detection,
            location = location,
        )
        return api.createEmergency(UUID.randomUUID().toString(), request).also { dao.upsertEmergencies(listOf(toCachedEmergency(it))) }
    }

    suspend fun createManualEmergency(location: CoordinateDto?): EmergencyDto {
        val now = Instant.now().toString()
        val event = EmergencyCreateRequest(
            sourceEventId = UUID.randomUUID().toString(),
            occurredAt = now,
            detection = DetectionDto(now, "manual_sos", 1f, 1f, "CRITICAL", listOf("manual_sos"), "user-initiated"),
            location = location,
        )
        return api.createEmergency(UUID.randomUUID().toString(), event).also { dao.upsertEmergencies(listOf(toCachedEmergency(it))) }
    }

    suspend fun resolveEmergency(id: String, reason: String): EmergencyDto =
        api.resolveEmergency(id, ResolveEmergencyRequest("RESOLVED", reason.trim())).also { dao.upsertEmergencies(listOf(toCachedEmergency(it))) }

    suspend fun cancelEmergency(id: String, reason: String): EmergencyDto =
        api.cancelEmergency(id, CancelEmergencyRequest(reason = reason.trim())).also { dao.upsertEmergencies(listOf(toCachedEmergency(it))) }

    suspend fun reportLocation(location: CoordinateDto): LocationPointDto = api.reportLocation(location)

    suspend fun currentLocation(eventId: String? = null): LocationPointDto? {
        val response = api.currentLocation(eventId)
        if (!response.isSuccessful) throw HttpException(response)
        return parseCurrentLocationResponse(response.body()?.use { it.string() })
    }

    suspend fun startSharing(eventId: String, contactIds: List<String>, seconds: Int): LocationSharingDto =
        api.startLocationSharing(LocationShareStartRequest(eventId, contactIds, seconds.coerceIn(60, 86_400)))

    suspend fun stopSharing(id: String): LocationSharingDto = api.stopLocationSharing(LocationShareStopRequest(id))
    suspend fun consents(): List<ConsentDto> = api.consents().items
    suspend fun setConsent(type: String, granted: Boolean): ConsentDto = api.setConsent(ConsentRequest(type, granted))
    suspend fun privacySettings(): PrivacySettingsDto = api.privacySettings()
    suspend fun updatePrivacySettings(audioDays: Int, locationDays: Int): PrivacySettingsDto =
        api.updatePrivacySettings(PrivacySettingsRequest(audioDays, locationDays))
    suspend fun notifications(): PagedResponse<Map<String, Any?>> = api.notifications()
    suspend fun registerPushToken(token: String, deviceId: String) = api.registerDevice(DeviceRegistrationRequest(deviceToken = token, deviceId = deviceId))
    suspend fun saveMonitoringPreference(enabled: Boolean) { dao.saveSetting(AppSettingEntity("monitoring_enabled", enabled.toString())) }
    suspend fun monitoringPreference(): Boolean = dao.setting("monitoring_enabled") == "true"
    suspend fun saveExplicitMicrophoneConsent(granted: Boolean) { dao.saveSetting(AppSettingEntity("microphone_consent", granted.toString())) }
    suspend fun hasExplicitMicrophoneConsent(): Boolean = dao.setting("microphone_consent") == "true"
    suspend fun isAuthenticated(): Boolean = !secureStore.get(SecureStore.ACCESS_TOKEN).isNullOrBlank()

    fun observeSecretSosSettings(): StateFlow<SecretSosSettings> = secretSosState.asStateFlow()

    fun currentSecretSosSettings(): SecretSosSettings = readSecretSosSettings().also { secretSosState.value = it }

    fun saveSecretSosPhrase(rawPhrase: String): SecretPhrasePolicy.ValidationResult {
        val validation = SecretPhrasePolicy.validate(rawPhrase)
        if (!validation.isValid) return validation
        val normalized = validation.normalizedPhrase!!
        secureStore.put(SecureStore.SECRET_SOS_PHRASE, normalized)
        val roundTripped = secureStore.get(SecureStore.SECRET_SOS_PHRASE)
        val enabled = secureStore.get(SecureStore.SECRET_SOS_ENABLED) == "true"
        secretSosState.value = SecretSosSettings(enabled = enabled, configuredPhrase = roundTripped)
        return validation
    }

    fun setSecretSosEnabled(enabled: Boolean) {
        val current = readSecretSosSettings()
        if (enabled) {
            require(current.phraseConfigured) { "Save a valid 2–4 word secret phrase before enabling keyword detection." }
        }
        secureStore.put(SecureStore.SECRET_SOS_ENABLED, enabled.toString())
        secretSosState.value = current.copy(enabled = enabled)
    }

    fun clearSecretSosPhrase() {
        secureStore.clearSecretSos()
        secretSosState.value = SecretSosSettings(enabled = false, configuredPhrase = null)
    }

    private fun readSecretSosSettings(): SecretSosSettings {
        val storedPhrase = secureStore.get(SecureStore.SECRET_SOS_PHRASE)
        val validPhrase = storedPhrase?.let { SecretPhrasePolicy.validate(it) }?.takeIf { it.isValid }?.normalizedPhrase
        val enabled = validPhrase != null && secureStore.get(SecureStore.SECRET_SOS_ENABLED) == "true"
        return SecretSosSettings(enabled = enabled, configuredPhrase = validPhrase)
    }

    private suspend fun saveSession(pair: AuthTokenResponse) {
        secureStore.put(SecureStore.ACCESS_TOKEN, pair.accessToken)
        secureStore.put(SecureStore.REFRESH_TOKEN, pair.refreshToken)
        pair.user?.let { saveUserMetadata(it) }
    }

    private suspend fun fetchAndSaveUser(): UserDto {
        val user = api.me()
        saveUserMetadata(user)
        return user
    }

    private suspend fun saveUserMetadata(user: UserDto) {
        val previousUserId = secureStore.get(SecureStore.USER_ID) ?: dao.sessionMetadata()?.userId
        if (shouldClearAccountCache(previousUserId, user.id)) {
            dao.clearContacts()
            dao.clearEmergencies()
            clearSecretSosPhrase()
        }
        secureStore.put(SecureStore.USER_ID, user.id)
        secureStore.put(SecureStore.USER_EMAIL, user.email)
        dao.saveSessionMetadata(SessionMetadataEntity(userId = user.id, email = user.email, displayName = user.displayName, emailVerified = user.emailVerified, cachedAtEpochMs = System.currentTimeMillis()))
    }

    private fun toCachedContact(value: ContactDto) = CachedContactEntity(
        id = value.id, displayName = value.displayName, phoneNumberE164 = value.phoneNumberE164,
        email = value.email, relationship = value.relationship,
        notificationChannelsJson = gson.toJson(value.notificationChannels), verifiedChannelsJson = gson.toJson(value.verifiedChannels), createdAt = value.createdAt,
    )

    private fun fromCachedContact(value: CachedContactEntity) = ContactDto(
        id = value.id, displayName = value.displayName, phoneNumberE164 = value.phoneNumberE164,
        email = value.email, relationship = value.relationship,
        notificationChannels = gson.fromJson(value.notificationChannelsJson, Array<String>::class.java)?.toList().orEmpty(),
        verifiedChannels = gson.fromJson(value.verifiedChannelsJson, Array<String>::class.java)?.toList().orEmpty(), createdAt = value.createdAt,
    )

    private fun toCachedEmergency(value: EmergencyDto) = CachedEmergencyEntity(
        id = value.id, occurredAt = value.occurredAt, status = value.status,
        riskLevel = value.detection.riskLevel, classification = value.detection.classification,
        riskScore = value.detection.riskScore, latitude = value.location?.latitude, longitude = value.location?.longitude,
    )

    private fun fromCachedEmergency(value: CachedEmergencyEntity) = EmergencyDto(
        id = value.id, source = "cached", occurredAt = value.occurredAt, status = value.status,
        detection = DetectionDto(value.occurredAt, value.classification, value.riskScore, value.riskScore, value.riskLevel, listOf(value.classification), "cached"),
        location = null, createdAt = value.occurredAt,
    )
}

internal fun shouldClearAccountCache(previousUserId: String?, nextUserId: String): Boolean =
    previousUserId != null && previousUserId != nextUserId

internal fun parseCurrentLocationResponse(body: String?): LocationPointDto? {
    if (body.isNullOrBlank()) return null
    val root = JsonParser.parseString(body)
    if (!root.isJsonObject) throw IllegalStateException("Unexpected location response.")
    val value = root.asJsonObject
    if (value.has("location")) {
        val location = value.get("location")
        return if (location == null || location.isJsonNull) null else Gson().fromJson(location, LocationPointDto::class.java)
    }
    return Gson().fromJson(value, LocationPointDto::class.java)
}

private suspend fun LocalDao.observeContactsSnapshot(): List<CachedContactEntity> =
    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { observeContacts().first() }

private suspend fun LocalDao.observeEmergenciesSnapshot(): List<CachedEmergencyEntity> =
    kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) { observeEmergencies().first() }
