package com.hushguard.android.ui

import android.app.Application
import android.os.Build
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessaging
import com.google.gson.JsonParser
import com.hushguard.android.HushGuardApplication
import com.hushguard.android.data.api.ContactDto
import com.hushguard.android.data.api.ContactRequest
import com.hushguard.android.data.api.ConsentDto
import com.hushguard.android.data.api.CoordinateDto
import com.hushguard.android.data.api.EmergencyDto
import com.hushguard.android.data.api.LocationPointDto
import com.hushguard.android.data.api.LocationSharingDto
import com.hushguard.android.data.api.PrivacySettingsDto
import com.hushguard.android.data.api.ProfileDto
import com.hushguard.android.data.api.UserDto
import com.hushguard.android.data.repository.HushGuardRepository
import com.hushguard.android.service.MonitoringService
import com.hushguard.android.service.LocationSharingService
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withContext
import retrofit2.HttpException
import java.time.Instant
import java.util.concurrent.ConcurrentHashMap

data class HushGuardUiState(
    val route: String = "splash",
    val busy: Boolean = false,
    val error: String? = null,
    val message: String? = null,
    val verificationToken: String? = null,
    val user: UserDto? = null,
    val profile: ProfileDto? = null,
    val contacts: List<ContactDto> = emptyList(),
    val emergencies: List<EmergencyDto> = emptyList(),
    val location: LocationPointDto? = null,
    val consents: List<ConsentDto> = emptyList(),
    val privacy: PrivacySettingsDto? = null,
    val notifications: List<Map<String, Any?>> = emptyList(),
    val activeShare: LocationSharingDto? = null,
    val secretSosEnabled: Boolean = false,
    val secretSosPhraseConfigured: Boolean = false,
    val secretSosWordCount: Int = 0,
)

class HushGuardViewModel(application: Application) : AndroidViewModel(application) {
    private val graph = (application as HushGuardApplication).graph
    private val repository: HushGuardRepository get() = graph.repository
    private val mutableState = MutableStateFlow(HushGuardUiState())
    val state: StateFlow<HushGuardUiState> = mutableState.asStateFlow()
    private val verificationTokensInFlight = ConcurrentHashMap.newKeySet<String>()
    private val verificationTokensAttempted = ConcurrentHashMap.newKeySet<String>()

    fun navigate(route: String) { mutableState.update { it.copy(route = route, error = null, message = null) } }

    fun bootstrap() = request {
        if (!repository.isAuthenticated()) mutableState.update { it.copy(route = "onboarding") }
        else {
            val user = repository.currentUser()
            registerPushIfConfigured()
            mutableState.update { it.copy(user = user, route = if (user.emailVerified) "home" else "verify") }
        }
    }

    fun register(email: String, password: String, displayName: String) = request {
        val registration = repository.register(email, password, displayName)
        val user = registration.user
        registerPushIfConfigured()
        mutableState.update {
            it.copy(
                user = user,
                route = if (user.emailVerified) "home" else "verify",
                message = registration.verificationEmailMessage
                    ?: if (registration.verificationEmailStatus == "sent") "Account created. A verification link was sent to your email."
                    else "Account created. Email delivery is unavailable; you can resend the verification email later.",
            )
        }
    }

    fun login(email: String, password: String) = request {
        val user = repository.login(email, password)
        registerPushIfConfigured()
        val linkToken = mutableState.value.verificationToken
        if (linkToken != null) {
            runCatching {
                repository.verifyEmail(linkToken)
                repository.currentUser()
            }.onSuccess { verifiedUser ->
                mutableState.update { it.copy(user = verifiedUser, verificationToken = null, route = if (verifiedUser.emailVerified) "home" else "verify", message = "Email verified.") }
            }.onFailure { error ->
                mutableState.update { it.copy(user = user, route = "verify", error = friendlyMessage(error as? Exception ?: RuntimeException(error))) }
            }
        } else {
            mutableState.update { it.copy(user = user, verificationToken = if (user.emailVerified) null else it.verificationToken, route = if (user.emailVerified) "home" else "verify", message = if (user.emailVerified) null else "Verify your email to finish setting up HushGuard.") }
        }
    }

    fun verifyEmail(token: String) = submitVerification(token, allowRepeat = true)

    fun verifyEmailFromLink(token: String) {
        submitVerification(token, allowRepeat = false)
    }

    private fun submitVerification(token: String, allowRepeat: Boolean) {
        val cleanToken = token.trim()
        if (cleanToken.isEmpty()) return
        if (!allowRepeat && cleanToken in verificationTokensAttempted) return
        if (!verificationTokensInFlight.add(cleanToken)) return
        verificationTokensAttempted.add(cleanToken)
        request {
            try {
                verifyEmailRequest(cleanToken)
            } finally {
                verificationTokensInFlight.remove(cleanToken)
            }
        }
    }

    private suspend fun verifyEmailRequest(cleanToken: String) {
        mutableState.update {
            it.copy(route = "verify", verificationToken = cleanToken, message = null)
        }
        if (!repository.isAuthenticated()) {
            mutableState.update {
                it.copy(message = "Sign in to the account that requested this email to finish verification.")
            }
            return
        }
        val result = repository.verifyEmail(cleanToken)
        val user = repository.currentUser()
        mutableState.update { it.copy(user = user, verificationToken = null, route = if (result.verified) "home" else "verify", message = result.message) }
    }

    fun resendVerification() = request {
        val result = repository.resendVerification()
        mutableState.update { it.copy(message = result.message) }
    }

    fun logout() = request {
        repository.saveMonitoringPreference(false)
        MonitoringService.stop(getApplication())
        repository.logout()
        mutableState.value = HushGuardUiState(route = "onboarding", message = "You have been signed out.")
    }

    fun loadHome() = request {
        val user = repository.currentUser()
        val events = repository.listEmergencies()
        val contacts = repository.listContacts()
        mutableState.update { it.copy(user = user, emergencies = events.items, contacts = contacts.items) }
    }

    fun loadContacts() = request {
        val result = repository.listContacts()
        mutableState.update { it.copy(contacts = result.items) }
    }

    fun saveContact(id: String?, name: String, phone: String?, email: String?, relationship: String?, channels: List<String>) = request {
        val saved = repository.saveContact(ContactRequest(name, phone?.takeIf(String::isNotBlank), email?.takeIf(String::isNotBlank), relationship?.takeIf(String::isNotBlank), channels), id)
        val contacts = mutableState.value.contacts.filterNot { it.id == saved.id } + saved
        mutableState.update { it.copy(contacts = contacts.sortedBy { it.displayName.lowercase() }, message = "Contact saved. Verification is required before delivery.") }
    }

    fun deleteContact(id: String) = request {
        repository.deleteContact(id)
        mutableState.update { it.copy(contacts = it.contacts.filterNot { contact -> contact.id == id }, message = "Contact removed.") }
    }

    fun sendContactChallenge(id: String, channel: String) = request {
        repository.sendContactChallenge(id, channel)
        mutableState.update { it.copy(message = "Contact verification challenge requested. A provider must be configured for delivery.") }
    }

    fun verifyContact(id: String, channel: String, code: String) = request {
        repository.verifyContact(id, channel, code)
        val contacts = repository.listContacts().items
        mutableState.update { it.copy(contacts = contacts, message = "Contact channel verified.") }
    }

    fun loadEmergencies() = request {
        mutableState.update { it.copy(emergencies = repository.listEmergencies().items) }
    }

    fun createManualEmergency(includeLocation: Boolean) = request {
        val location = if (includeLocation) {
            require(graph.locationProvider.hasPermission()) { "Grant Android location permission before attaching coordinates." }
            require(repository.consents().any { it.consentType == "LIVE_LOCATION" && it.granted }) { "Grant LIVE_LOCATION consent before attaching coordinates." }
            currentCoordinate(null) ?: error("The device could not obtain a GPS location. The emergency event was not sent; try again outdoors.")
        } else null
        val event = repository.createManualEmergency(location)
        mutableState.update { it.copy(emergencies = listOf(event) + it.emergencies.filterNot { old -> old.id == event.id }, message = "Manual emergency event sent to HushGuard.") }
    }

    fun resolveEmergency(id: String, reason: String, cancelled: Boolean = false) = request {
        val event = if (cancelled) repository.cancelEmergency(id, reason) else repository.resolveEmergency(id, reason)
        MonitoringService.eventResolved(getApplication(), id)
        mutableState.update { it.copy(emergencies = it.emergencies.map { old -> if (old.id == id) event else old }, message = "Emergency status updated to ${event.status}.") }
    }

    fun loadLocation() = request {
        val location = repository.currentLocation()
        mutableState.update { it.copy(location = location, message = if (location == null) "No location has been shared with HushGuard yet." else null) }
    }

    fun publishCurrentLocation(eventId: String? = null) = request {
        require(graph.locationProvider.hasPermission()) { "Grant Android location permission before sharing coordinates." }
        require(repository.consents().any { it.consentType == "LIVE_LOCATION" && it.granted }) { "Grant LIVE_LOCATION consent in Privacy before uploading coordinates." }
        val coordinate = currentCoordinate(eventId) ?: error("The device could not obtain a GPS location. Try again outdoors.")
        val result = repository.reportLocation(coordinate)
        mutableState.update { it.copy(location = result, message = "Location shared with HushGuard at ${result.recordedAt}.") }
    }

    fun startLocationSharing(eventId: String, contactIds: List<String>, seconds: Int) = request {
        require(contactIds.isNotEmpty()) { "Select at least one verified trusted contact." }
        require(graph.locationProvider.hasPermission()) { "Grant Android location permission before starting a live share." }
        require(repository.consents().any { it.consentType == "LIVE_LOCATION" && it.granted }) { "Grant LIVE_LOCATION consent before starting a live share." }
        require(Build.VERSION.SDK_INT < 33 || androidx.core.content.ContextCompat.checkSelfPermission(getApplication(), android.Manifest.permission.POST_NOTIFICATIONS) == android.content.pm.PackageManager.PERMISSION_GRANTED) {
            "Allow notifications so Android can show the active location-sharing service."
        }
        val verifiedContactIds = repository.listContacts().items.filter { it.verifiedChannels.isNotEmpty() }.map { it.id }.toSet()
        require(contactIds.all { it in verifiedContactIds }) { "Only your verified trusted contacts can access a live share." }
        val share = repository.startSharing(eventId, contactIds, seconds.coerceIn(60, 86_400))
        LocationSharingService.start(getApplication(), share.id, eventId)
        mutableState.update { it.copy(activeShare = share, message = "Location sharing status: ${share.status}.") }
    }

    fun stopLocationSharing(id: String) = request {
        val share = repository.stopSharing(id)
        LocationSharingService.stop(getApplication())
        mutableState.update { it.copy(activeShare = share, message = "Location sharing stopped.") }
    }

    fun loadPrivacy() = request {
        val consents = repository.consents()
        val settings = repository.privacySettings()
        mutableState.update { it.copy(consents = consents, privacy = settings) }
    }

    fun setConsent(type: String, granted: Boolean) = request {
        val result = repository.setConsent(type, granted)
        val latest = repository.consents()
        if (type == "LIVE_LOCATION" && !granted) LocationSharingService.stop(getApplication())
        mutableState.update { it.copy(consents = latest, message = "${result.consentType} consent ${if (granted) "granted" else "revoked"}.") }
    }

    fun updateRetention(audioDays: Int, locationDays: Int) = request {
        val settings = repository.updatePrivacySettings(audioDays, locationDays)
        mutableState.update { it.copy(privacy = settings, message = "Privacy settings saved.") }
    }

    fun loadProfile() = request {
        mutableState.update { it.copy(profile = repository.profile()) }
    }

    fun saveProfile(displayName: String, phone: String?) = request {
        val profile = repository.updateProfile(displayName, phone)
        val user = runCatching { repository.currentUser() }.getOrNull()
        mutableState.update { it.copy(profile = profile, user = user ?: it.user, message = "Profile updated.") }
    }

    fun loadNotifications() = request {
        mutableState.update { it.copy(notifications = repository.notifications().items) }
    }

    fun startMonitoring(explicitConsent: Boolean) = request {
        require(explicitConsent) { "Explicit microphone consent is required." }
        repository.saveExplicitMicrophoneConsent(true)
        repository.saveMonitoringPreference(true)
        MonitoringService.start(getApplication())
        mutableState.update { it.copy(message = "Starting visible microphone monitoring.") }
    }

    fun stopMonitoring() = request {
        repository.saveMonitoringPreference(false)
        MonitoringService.stop(getApplication())
        mutableState.update { it.copy(message = "Monitoring stopped.") }
    }

    fun loadProtectionSettings() {
        viewModelScope.launch {
            val settings = withContext(Dispatchers.IO) { repository.currentSecretSosSettings() }
            mutableState.update {
                it.copy(
                    secretSosEnabled = settings.enabled,
                    secretSosPhraseConfigured = settings.phraseConfigured,
                    secretSosWordCount = settings.wordCount,
                )
            }
        }
    }

    fun saveSecretSosPhrase(rawPhrase: String, onSaved: () -> Unit = {}) {
        viewModelScope.launch {
            mutableState.update { it.copy(error = null, message = null) }
            val result = withContext(Dispatchers.IO) { repository.saveSecretSosPhrase(rawPhrase) }
            if (!result.isValid) {
                mutableState.update { it.copy(error = result.error) }
                return@launch
            }
            val settings = withContext(Dispatchers.IO) { repository.currentSecretSosSettings() }
            mutableState.update {
                it.copy(
                    secretSosEnabled = settings.enabled,
                    secretSosPhraseConfigured = settings.phraseConfigured,
                    secretSosWordCount = settings.wordCount,
                    error = null,
                    message = "Secret SOS phrase saved encrypted on this device (${settings.wordCount} words).",
                )
            }
            onSaved()
        }
    }

    fun setSecretSosEnabled(enabled: Boolean) {
        viewModelScope.launch {
            mutableState.update { it.copy(error = null, message = null) }
            runCatching {
                withContext(Dispatchers.IO) {
                    repository.setSecretSosEnabled(enabled)
                    repository.currentSecretSosSettings()
                }
            }.onSuccess { settings ->
                mutableState.update {
                    it.copy(
                        secretSosEnabled = settings.enabled,
                        secretSosPhraseConfigured = settings.phraseConfigured,
                        secretSosWordCount = settings.wordCount,
                        message = if (settings.enabled) {
                            "Secret SOS keyword detection enabled."
                        } else {
                            "Secret SOS keyword detection disabled."
                        },
                    )
                }
            }.onFailure { err ->
                mutableState.update {
                    it.copy(error = err.message ?: "Could not update Secret SOS setting.")
                }
            }
        }
    }

    fun clearSecretSosPhrase() {
        viewModelScope.launch {
            withContext(Dispatchers.IO) { repository.clearSecretSosPhrase() }
            mutableState.update {
                it.copy(
                    secretSosEnabled = false,
                    secretSosPhraseConfigured = false,
                    secretSosWordCount = 0,
                    error = null,
                    message = "Secret SOS phrase removed from this device.",
                )
            }
        }
    }

    private suspend fun currentCoordinate(eventId: String?): CoordinateDto? {
        val location = graph.locationProvider.current() ?: return null
        return CoordinateDto(location.latitude, location.longitude, location.accuracy, Instant.now().toString(), eventId)
    }

    private suspend fun registerPushIfConfigured() {
        if (FirebaseApp.getApps(getApplication<Application>()).isEmpty()) return
        runCatching {
            val token = FirebaseMessaging.getInstance().token.await()
            val deviceId = graph.secureStore.get("push_device_id") ?: java.util.UUID.randomUUID().toString().also {
                graph.secureStore.put("push_device_id", it)
            }
            repository.registerPushToken(token, deviceId)
        }
    }

    private fun request(block: suspend () -> Unit) {
        viewModelScope.launch {
            mutableState.update { it.copy(busy = true, error = null, message = null) }
            try { block() }
            catch (cancelled: CancellationException) { throw cancelled }
            catch (error: Exception) { mutableState.update { it.copy(error = friendlyMessage(error)) } }
            finally { mutableState.update { it.copy(busy = false) } }
        }
    }

    private fun friendlyMessage(error: Exception): String {
        val http = error as? HttpException ?: return error.message?.takeIf(String::isNotBlank) ?: "Request failed. Check your connection and try again."
        val body = runCatching { http.response()?.errorBody()?.string() }.getOrNull().orEmpty()
        val parsed = runCatching {
            val root = JsonParser.parseString(body).asJsonObject
            val detail = root.get("detail") ?: root.get("error")
            if (detail?.isJsonObject == true) detail.asJsonObject.get("message")?.asString else detail?.asString
        }.getOrNull()
        return parsed ?: when (http.code()) {
            401 -> "Your session expired. Sign in again."
            403 -> "This action is not permitted for your account or consent settings."
            404 -> "The requested HushGuard record was not found."
            409 -> "This request conflicts with the current account state."
            422 -> "Some fields did not meet the API validation rules."
            429 -> "Too many requests. Wait a moment and try again."
            503 -> "A required backend provider is not configured or available."
            else -> "HushGuard API request failed (HTTP ${http.code()})."
        }
    }
}
