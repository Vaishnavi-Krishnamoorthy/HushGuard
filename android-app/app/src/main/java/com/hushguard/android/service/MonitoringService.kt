package com.hushguard.android.service

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import androidx.annotation.VisibleForTesting
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.hushguard.android.HushGuardApplication
import com.hushguard.android.MainActivity
import com.hushguard.android.R
import com.hushguard.android.ai.AudioFeatureExtractor
import com.hushguard.android.ai.AudioEvidenceTimeline
import com.hushguard.android.ai.OnnxDistressClassifier
import com.hushguard.android.ai.RiskAssessment
import com.hushguard.android.ai.RiskAssessmentEngine
import com.hushguard.android.ai.SecretPhraseMatcher
import com.hushguard.android.ai.VoskKeywordRecognizer
import com.hushguard.android.data.api.CoordinateDto
import com.hushguard.android.location.DeviceLocationProvider
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import java.time.Instant
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.max

enum class MonitorStatus { OFF, STARTING, ACTIVE, ERROR }

object MonitorStateBus {
    @Volatile var status: MonitorStatus = MonitorStatus.OFF
        private set
    @Volatile var message: String = "Monitoring is off."
        private set
    private val listeners = mutableSetOf<(MonitorStatus, String) -> Unit>()
    @Synchronized fun observe(listener: (MonitorStatus, String) -> Unit) { listeners += listener; listener(status, message) }
    @Synchronized fun remove(listener: (MonitorStatus, String) -> Unit) { listeners -= listener }
    @Synchronized fun update(newStatus: MonitorStatus, newMessage: String) {
        status = newStatus; message = newMessage
        listeners.toList().forEach { it(newStatus, newMessage) }
    }
}

class MonitoringService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val alertPending = AtomicBoolean(false)
    private val keywordResetRequested = AtomicBoolean(false)
    private var monitorJob: Job? = null
    private var locationJob: Job? = null
    @Volatile private var decision: CompletableDeferred<Boolean>? = null
    @Volatile private var activeEventId: String? = null
    @Volatile private var activeKeywordMatcher: SecretPhraseMatcher? = null
    @Volatile private var keywordChannelForTesting: Channel<ShortArray>? = null
    @Volatile private var keywordRecognizerReady: Boolean = false
    @Volatile private var pauseLiveKeywordMicForTest: Boolean = false
    @Volatile private var keywordWorkerStageForTest: String = "not_started"

    override fun onCreate() {
        super.onCreate()
        activeInstanceForTesting = this
        createNotificationChannels()
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        when (intent?.action) {
            ACTION_STOP -> { stopRequested(startId); return START_NOT_STICKY }
            ACTION_DECISION_SAFE -> { decision?.complete(false); return START_STICKY }
            ACTION_DECISION_SEND -> { decision?.complete(true); return START_STICKY }
            ACTION_EVENT_RESOLVED -> {
                if (intent.getStringExtra(EXTRA_EVENT_ID) == activeEventId) stopLocationUpdates()
                return START_STICKY
            }
        }
        if (intent?.action != null && intent.action != ACTION_START) return START_NOT_STICKY
        if (monitorJob?.isActive == true) return START_STICKY
        MonitorStateBus.update(MonitorStatus.STARTING, "Loading on-device acoustic model…")
        monitorJob = scope.launch {
            try {
                val repository = (application as HushGuardApplication).graph.repository
                val microphoneGranted = ContextCompat.checkSelfPermission(
                    this@MonitoringService,
                    Manifest.permission.RECORD_AUDIO,
                ) == PackageManager.PERMISSION_GRANTED
                val notificationGranted = Build.VERSION.SDK_INT < 33 || ContextCompat.checkSelfPermission(
                    this@MonitoringService,
                    Manifest.permission.POST_NOTIFICATIONS,
                ) == PackageManager.PERMISSION_GRANTED
                val canStart = canResumeMicrophoneMonitoring(
                    monitoringEnabled = repository.monitoringPreference(),
                    explicitConsent = repository.hasExplicitMicrophoneConsent(),
                    microphonePermissionGranted = microphoneGranted,
                    notificationPermissionGranted = notificationGranted,
                )
                if (!canStart) {
                    MonitorStateBus.update(MonitorStatus.OFF, "Monitoring is off. Confirm consent and permissions to start.")
                    stopSelf(startId)
                    return@launch
                }
                withContext(Dispatchers.Main.immediate) {
                    ServiceCompat.startForeground(
                        this@MonitoringService,
                        NOTIFICATION_ID,
                        monitoringNotification(),
                        ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE,
                    )
                }
                monitorAudio()
            } catch (cancelled: kotlinx.coroutines.CancellationException) {
                throw cancelled
            } catch (error: Exception) {
                fail(error.message?.take(120) ?: "Microphone monitoring could not start.")
            }
        }
        return START_STICKY
    }

    private fun stopRequested(startId: Int) {
        decision?.complete(false)
        monitorJob?.cancel()
        monitorJob = null
        locationJob?.cancel()
        locationJob = null
        scope.launch {
            try {
                (application as HushGuardApplication).graph.repository.saveMonitoringPreference(false)
            } finally {
                MonitorStateBus.update(MonitorStatus.OFF, "Monitoring is off.")
                manager().cancel(NOTIFICATION_ID)
                ServiceCompat.stopForeground(this@MonitoringService, ServiceCompat.STOP_FOREGROUND_REMOVE)
                stopSelf(startId)
            }
        }
    }

    private suspend fun monitorAudio() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            fail("Microphone permission is required.")
            return
        }
        val repository = (application as HushGuardApplication).graph.repository
        val initialKeywordSettings = repository.currentSecretSosSettings()
        val keywordMatcher = SecretPhraseMatcher().apply {
            updatePhrase(if (initialKeywordSettings.isArmed) initialKeywordSettings.configuredPhrase else null)
        }
        activeKeywordMatcher = keywordMatcher
        val keywordChannel = Channel<ShortArray>(capacity = 32, onBufferOverflow = BufferOverflow.DROP_OLDEST)
        val acousticChannel = Channel<AcousticWindow>(capacity = 2, onBufferOverflow = BufferOverflow.DROP_OLDEST)
        keywordChannelForTesting = keywordChannel
        var settingsJob: Job? = null
        var keywordJob: Job? = null
        var acousticJob: Job? = null
        val wakeLock = runCatching {
            getSystemService(PowerManager::class.java)
                ?.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "HushGuard::MicrophoneMonitor")
                ?.apply { setReferenceCounted(false) }
        }.getOrNull()
        var classifier: OnnxDistressClassifier? = null
        var recorder: AudioRecord? = null
        try {
            runCatching { wakeLock?.acquire(WAKE_LOCK_TIMEOUT_MS) }
            var lastWakeRefreshMs = android.os.SystemClock.elapsedRealtime()
            classifier = withContext(Dispatchers.Default) { OnnxDistressClassifier(this@MonitoringService) }
            val engine = RiskAssessmentEngine()
            acousticJob = scope.launch(Dispatchers.Default) {
                val activeClassifier = classifier
                for (window in acousticChannel) {
                    val prediction = activeClassifier.predict(window.samples, window.startSample, window.endSample)
                    val assessment = engine.evaluate(prediction)
                    if (assessment.shouldAlert && alertPending.compareAndSet(false, true)) {
                        keywordMatcher.setVerificationInProgress(true)
                        scope.launch { verifyAndDispatch(EmergencyTrigger.Acoustic(assessment)) }
                    }
                    activeEventId?.let { postEmergencyLocationIfAllowed(it) }
                }
            }
            settingsJob = scope.launch {
                repository.observeSecretSosSettings().collect { settings ->
                    keywordMatcher.updatePhrase(if (settings.isArmed) settings.configuredPhrase else null)
                    keywordChannel.trySend(ShortArray(0))
                }
            }
            keywordJob = scope.launch(Dispatchers.Default) {
                var keywordRecognizer: VoskKeywordRecognizer? = null
                var voskUnavailable = false
                keywordWorkerStageForTest = "loop_waiting"
                try {
                    for (samples in keywordChannel) {
                        val settings = repository.observeSecretSosSettings().value
                        if (!settings.isArmed) {
                            keywordWorkerStageForTest = "disarmed"
                            keywordRecognizerReady = false
                            if (keywordRecognizer != null) {
                                keywordRecognizer.close()
                                keywordRecognizer = null
                            }
                            voskUnavailable = false
                            continue
                        }
                        if (keywordRecognizer == null && !voskUnavailable) {
                            keywordWorkerStageForTest = "initializing_vosk"
                            val initResult = runCatching { VoskKeywordRecognizer(this@MonitoringService) }
                            keywordRecognizer = initResult.getOrNull()
                            keywordRecognizerReady = keywordRecognizer != null
                            keywordWorkerStageForTest = if (keywordRecognizer != null) {
                                "ready"
                            } else {
                                "failed:${initResult.exceptionOrNull()?.javaClass?.simpleName}"
                            }
                            if (keywordRecognizer == null) {
                                voskUnavailable = true
                                MonitorStateBus.update(
                                    MonitorStatus.ACTIVE,
                                    "Microphone active · acoustic model on (voice SOS model unavailable)",
                                )
                            }
                        }
                        val recognizer = keywordRecognizer ?: continue
                        if (keywordResetRequested.compareAndSet(true, false)) {
                            recognizer.reset()
                        }
                        if (samples.isEmpty()) continue
                        val match = recognizer.processPcm16(samples, samples.size, keywordMatcher)
                        if (match.matched && alertPending.compareAndSet(false, true)) {
                            keywordMatcher.setVerificationInProgress(true)
                            scope.launch { verifyAndDispatch(EmergencyTrigger.SecretKeyword) }
                        }
                    }
                } finally {
                    runCatching { keywordRecognizer?.close() }
                }
            }

            val minimum = AudioRecord.getMinBufferSize(AudioFeatureExtractor.SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
            check(minimum > 0) { "This device cannot record 16 kHz mono audio." }
            val bufferBytes = max(minimum, AudioFeatureExtractor.HOP_SAMPLES * 4)
            recorder = AudioRecord.Builder()
                .setAudioSource(MediaRecorder.AudioSource.MIC)
                .setAudioFormat(AudioFormat.Builder()
                    .setSampleRate(AudioFeatureExtractor.SAMPLE_RATE)
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                    .setChannelMask(AudioFormat.CHANNEL_IN_MONO)
                    .build())
                .setBufferSizeInBytes(bufferBytes)
                .build()
            check(recorder.state == AudioRecord.STATE_INITIALIZED) { "Microphone could not be initialized." }
            recorder.startRecording()
            val ring = FloatRing(AudioFeatureExtractor.WINDOW_SAMPLES)
            val chunk = ShortArray(AudioFeatureExtractor.HOP_SAMPLES / 2)
            var samplesRead = 0L
            var nextWindowSample = AudioFeatureExtractor.WINDOW_SAMPLES.toLong()
            MonitorStateBus.update(MonitorStatus.ACTIVE, "Microphone active · audio is analyzed on this device")
            updateMonitoringNotification("Microphone active · audio stays on this device")

            while (scope.isActive && monitorJob?.isActive == true) {
                val nowElapsed = android.os.SystemClock.elapsedRealtime()
                if (nowElapsed - lastWakeRefreshMs >= WAKE_LOCK_REFRESH_MS) {
                    runCatching { wakeLock?.acquire(WAKE_LOCK_TIMEOUT_MS) }
                    lastWakeRefreshMs = nowElapsed
                }
                val count = recorder.read(chunk, 0, chunk.size, AudioRecord.READ_BLOCKING)
                if (count == AudioRecord.ERROR_DEAD_OBJECT || count == AudioRecord.ERROR_INVALID_OPERATION || count == AudioRecord.ERROR_BAD_VALUE) {
                    throw IllegalStateException("Microphone read failed ($count).")
                }
                if (count <= 0) continue
                if (!pauseLiveKeywordMicForTest && repository.observeSecretSosSettings().value.isArmed) {
                    keywordChannel.trySend(chunk.copyOf(count))
                }
                for (i in 0 until count) ring.add(chunk[i] / 32768f)
                samplesRead += count
                if (ring.isFull && samplesRead >= nextWindowSample) {
                    nextWindowSample += AudioFeatureExtractor.HOP_SAMPLES
                    val evidence = AudioEvidenceTimeline.latestWindow(samplesRead)
                    acousticChannel.trySend(AcousticWindow(ring.snapshot(), evidence.startSample, evidence.endSample))
                }
            }
        } catch (cancelled: kotlinx.coroutines.CancellationException) {
            throw cancelled
        } catch (error: Exception) {
            fail(error.message?.take(120) ?: "Audio monitoring stopped unexpectedly.")
        } finally {
            settingsJob?.cancel()
            keywordChannel.close()
            acousticChannel.close()
            keywordChannelForTesting = null
            keywordRecognizerReady = false
            pauseLiveKeywordMicForTest = false
            withContext(NonCancellable) {
                keywordJob?.cancelAndJoin()
                acousticJob?.cancelAndJoin()
            }
            activeKeywordMatcher = null
            runCatching { recorder?.stop() }
            recorder?.release()
            classifier?.close()
            runCatching { if (wakeLock?.isHeld == true) wakeLock.release() }
            if (MonitorStateBus.status != MonitorStatus.ERROR) MonitorStateBus.update(MonitorStatus.OFF, "Monitoring is off.")
        }
    }

    private suspend fun verifyAndDispatch(trigger: EmergencyTrigger) {
        try {
            val pending = CompletableDeferred<Boolean>()
            decision = pending
            postEmergencyVerification(trigger)
            val send = withTimeoutOrNull(VERIFICATION_WINDOW_MS) { pending.await() } ?: true
            cancelEmergencyVerification()
            if (!send) {
                updateMonitoringNotification("Alert cancelled · monitoring remains on")
                return
            }
            val app = application as HushGuardApplication
            val repository = app.graph.repository
            val location = runCatching { currentCoordinate(repository, null) }.getOrNull()
            val event = repository.createAiEmergency(trigger.toDetection(), location)
            activeEventId = event.id
            if (location != null) beginLocationUpdates(event.id)
            showEmergencySent("Emergency event sent to HushGuard. Check event status for contact delivery.")
        } catch (error: Exception) {
            showEmergencySent("Emergency event could not be sent. Open HushGuard to retry or call local emergency services.")
            MonitorStateBus.update(MonitorStatus.ACTIVE, "Alert delivery failed · monitoring continues")
        } finally {
            decision = null
            activeKeywordMatcher?.setVerificationInProgress(false)
            keywordResetRequested.set(true)
            alertPending.set(false)
        }
    }

    private suspend fun currentCoordinate(repository: com.hushguard.android.data.repository.HushGuardRepository, eventId: String?): CoordinateDto? {
        if (!hasLocationPermission()) return null
        if (runCatching { repository.consents().none { it.consentType == "LIVE_LOCATION" && it.granted } }.getOrDefault(true)) return null
        val location = DeviceLocationProvider(this).current() ?: return null
        return CoordinateDto(location.latitude, location.longitude, location.accuracy, Instant.now().toString(), eventId)
    }

    private fun beginLocationUpdates(eventId: String) {
        if (!hasLocationPermission()) return
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED && ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED) return
        runCatching {
            ServiceCompat.startForeground(
                this,
                NOTIFICATION_ID,
                monitoringNotification("Monitoring active · emergency location updates enabled"),
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE or ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION,
            )
        }
        locationJob?.cancel()
        locationJob = scope.launch {
            DeviceLocationProvider(this@MonitoringService).updates(30_000).collect { location ->
                if (activeEventId != eventId) return@collect
                val app = application as HushGuardApplication
                runCatching {
                    app.graph.repository.reportLocation(CoordinateDto(location.latitude, location.longitude, location.accuracy, Instant.now().toString(), eventId))
                }.onFailure { MonitorStateBus.update(MonitorStatus.ACTIVE, "Location update unavailable · check connection") }
            }
        }
    }

    private suspend fun postEmergencyLocationIfAllowed(eventId: String) {
        if (locationJob?.isActive == true || !hasLocationPermission()) return
        val app = application as HushGuardApplication
        if (runCatching { app.graph.repository.consents().none { it.consentType == "LIVE_LOCATION" && it.granted } }.getOrDefault(true)) return
        beginLocationUpdates(eventId)
    }

    private fun postEmergencyVerification(trigger: EmergencyTrigger) {
        val notification = NotificationCompat.Builder(this, EMERGENCY_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_alert)
            .setContentTitle(trigger.verificationTitle())
            .setContentText(trigger.verificationMessage())
            .setCategory(NotificationCompat.CATEGORY_ALARM)
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setSilent(true)
            .setAutoCancel(false)
            .addAction(0, "I'm safe", actionPendingIntent(ACTION_DECISION_SAFE, NOTIFICATION_ID + 1))
            .addAction(0, "Send alert now", actionPendingIntent(ACTION_DECISION_SEND, NOTIFICATION_ID + 2))
            .build()
        manager().notify(EMERGENCY_NOTIFICATION_ID, notification)
    }

    private fun cancelEmergencyVerification() { manager().cancel(EMERGENCY_NOTIFICATION_ID) }

    private fun showEmergencySent(message: String) {
        manager().notify(
            EMERGENCY_NOTIFICATION_ID,
            NotificationCompat.Builder(this, EMERGENCY_CHANNEL)
                .setSmallIcon(android.R.drawable.ic_dialog_alert)
                .setContentTitle("HushGuard emergency status")
                .setContentText(message)
                .setStyle(NotificationCompat.BigTextStyle().bigText(message))
                .setAutoCancel(true)
                .build(),
        )
    }

    private fun monitoringNotification(text: String = "Microphone active · audio stays on this device"): Notification =
        NotificationCompat.Builder(this, MONITOR_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_lock_lock)
            .setContentTitle("HushGuard protection is on")
            .setContentText(text)
            .setOngoing(true)
            .setOnlyAlertOnce(true)
            .setCategory(NotificationCompat.CATEGORY_SERVICE)
            .setContentIntent(PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), pendingFlags()))
            .addAction(0, "Stop monitoring", actionPendingIntent(ACTION_STOP, NOTIFICATION_ID))
            .build()

    private fun updateMonitoringNotification(text: String) = manager().notify(NOTIFICATION_ID, monitoringNotification(text))

    private fun actionPendingIntent(action: String, requestCode: Int): PendingIntent {
        val intent = Intent(this, MonitoringService::class.java).setAction(action)
        return PendingIntent.getService(this, requestCode, intent, pendingFlags())
    }

    private fun pendingFlags() = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 23) PendingIntent.FLAG_IMMUTABLE else 0)

    private fun manager() = getSystemService(NotificationManager::class.java)

    private fun createNotificationChannels() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager().createNotificationChannel(NotificationChannel(MONITOR_CHANNEL, getString(R.string.monitoring_channel_name), NotificationManager.IMPORTANCE_LOW).apply {
                description = getString(R.string.monitoring_channel_description)
                setShowBadge(false)
            })
            manager().createNotificationChannel(NotificationChannel(EMERGENCY_CHANNEL, getString(R.string.emergency_channel_name), NotificationManager.IMPORTANCE_HIGH).apply {
                description = getString(R.string.emergency_channel_description)
                setSound(null, null)
                enableVibration(false)
            })
        }
    }

    private fun hasLocationPermission(): Boolean =
        ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED

    private fun fail(message: String) {
        MonitorStateBus.update(MonitorStatus.ERROR, message)
        manager().notify(NOTIFICATION_ID, monitoringNotification("Stopped · $message").also { it.flags = 0 })
        stopMonitoring()
        stopSelf()
    }

    private fun stopLocationUpdates() { locationJob?.cancel(); locationJob = null; activeEventId = null }

    private fun stopMonitoring() {
        decision?.complete(false)
        monitorJob?.cancel()
        monitorJob = null
        locationJob?.cancel()
        locationJob = null
        MonitorStateBus.update(MonitorStatus.OFF, "Monitoring is off.")
        manager().cancel(NOTIFICATION_ID)
        ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE)
    }

    override fun onDestroy() {
        if (activeInstanceForTesting === this) activeInstanceForTesting = null
        stopMonitoring()
        scope.cancel()
        super.onDestroy()
    }

    @VisibleForTesting
    internal fun isKeywordRecognizerReadyForTest(): Boolean = keywordRecognizerReady

    @VisibleForTesting
    internal fun keywordWorkerStageForTest(): String = keywordWorkerStageForTest

    @VisibleForTesting
    internal fun isAlertPendingForTest(): Boolean = alertPending.get()

    @VisibleForTesting
    internal fun feedKeywordAudioForTest(samples: ShortArray) {
        pauseLiveKeywordMicForTest = true
        val chunkSize = AudioFeatureExtractor.HOP_SAMPLES / 2
        var offset = 0
        while (offset < samples.size) {
            val end = minOf(samples.size, offset + chunkSize)
            keywordChannelForTesting?.trySend(samples.copyOfRange(offset, end))
            offset = end
        }
    }

    @VisibleForTesting
    internal fun resetKeywordMatcherForTest() {
        activeKeywordMatcher?.clearCooldownForTest()
        keywordResetRequested.set(true)
    }

    override fun onBind(intent: Intent?): IBinder? = null

    private class AcousticWindow(
        val samples: FloatArray,
        val startSample: Long,
        val endSample: Long,
    )

    private class FloatRing(private val capacity: Int) {
        private val values = FloatArray(capacity)
        private var write = 0
        private var count = 0
        val isFull get() = count == capacity
        fun add(value: Float) { values[write] = value; write = (write + 1) % capacity; count = minOf(capacity, count + 1) }
        fun snapshot(): FloatArray {
            val result = FloatArray(capacity)
            val start = if (count == capacity) write else 0
            for (i in 0 until count) result[capacity - count + i] = values[(start + i) % capacity]
            return result
        }
    }

    companion object {
        const val ACTION_START = "com.hushguard.android.action.START_MONITORING"
        const val ACTION_STOP = "com.hushguard.android.action.STOP_MONITORING"
        const val ACTION_DECISION_SAFE = "com.hushguard.android.action.DECISION_SAFE"
        const val ACTION_DECISION_SEND = "com.hushguard.android.action.DECISION_SEND"
        const val ACTION_EVENT_RESOLVED = "com.hushguard.android.action.EVENT_RESOLVED"
        const val EXTRA_EVENT_ID = "event_id"
        private const val MONITOR_CHANNEL = "hushguard_monitoring"
        private const val EMERGENCY_CHANNEL = "hushguard_emergency"
        private const val NOTIFICATION_ID = 4100
        private const val EMERGENCY_NOTIFICATION_ID = 4101
        private const val VERIFICATION_WINDOW_MS = 15_000L
        private const val WAKE_LOCK_TIMEOUT_MS = 30 * 60 * 1000L
        private const val WAKE_LOCK_REFRESH_MS = 20 * 60 * 1000L

        @Volatile
        @VisibleForTesting
        internal var activeInstanceForTesting: MonitoringService? = null

        fun start(context: Context) {
            val intent = Intent(context, MonitoringService::class.java).setAction(ACTION_START)
            ContextCompat.startForegroundService(context, intent)
        }
        fun stop(context: Context) {
            context.startService(Intent(context, MonitoringService::class.java).setAction(ACTION_STOP))
        }
        fun eventResolved(context: Context, eventId: String) {
            context.startService(Intent(context, MonitoringService::class.java).setAction(ACTION_EVENT_RESOLVED).putExtra(EXTRA_EVENT_ID, eventId))
        }
    }
}
