package com.hushguard.android

import android.Manifest
import android.accessibilityservice.AccessibilityService
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.SystemClock
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.platform.app.InstrumentationRegistry
import com.google.gson.Gson
import com.google.gson.JsonParser
import com.hushguard.android.ai.VoskKeywordRecognizerInstrumentedTest
import com.hushguard.android.data.api.HushGuardApi
import com.hushguard.android.data.local.LocalDatabase
import com.hushguard.android.data.repository.HushGuardRepository
import com.hushguard.android.data.security.SecureStore
import com.hushguard.android.service.MonitorStateBus
import com.hushguard.android.service.MonitorStatus
import com.hushguard.android.service.MonitoringService
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.io.File
import java.util.concurrent.TimeUnit

class SecretSosServiceInstrumentedTest {

    @Test
    fun secretPhraseIsStoredEncryptedAndEndToEndKeywordVerificationHandlesCancelAndSendInBackground() {
        val target = ApplicationProvider.getApplicationContext<Context>()
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        instrumentation.uiAutomation.grantRuntimePermission(target.packageName, Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) {
            instrumentation.uiAutomation.grantRuntimePermission(target.packageName, Manifest.permission.POST_NOTIFICATIONS)
        }

        val app = target.applicationContext as HushGuardApplication
        val graph = app.graph
        if (MonitoringService.activeInstanceForTesting != null || MonitorStateBus.status != MonitorStatus.OFF) {
            MonitoringService.stop(target)
            awaitCondition(10_000) {
                MonitoringService.activeInstanceForTesting == null && MonitorStateBus.status == MonitorStatus.OFF
            }
        }
        val secureStore = graph.secureStore
        val server = MockWebServer()
        server.start()
        val testApi = Retrofit.Builder()
            .baseUrl(server.url("/"))
            .addConverterFactory(GsonConverterFactory.create(Gson()))
            .build()
            .create(HushGuardApi::class.java)
        val testRepository = HushGuardRepository(testApi, graph.database.dao(), secureStore)
        graph.repositoryOverride = testRepository

        server.enqueue(
            MockResponse().setResponseCode(201).setBody(
                """
                {
                  "id": "evt-secret-device-1",
                  "source": "mobile_app",
                  "source_event_id": "src-device-1",
                  "occurred_at": "2026-12-10T08:00:00Z",
                  "status": "OPEN",
                  "detection": {
                    "timestamp": "2026-12-10T08:00:00Z",
                    "classification": "secret_sos_keyword",
                    "confidence": 1.0,
                    "risk_score": 1.0,
                    "risk_level": "CRITICAL",
                    "events": ["secret_sos_keyword"],
                    "model_version": "vosk-en-us-small-0.15"
                  },
                  "created_at": "2026-12-10T08:00:00Z"
                }
                """.trimIndent(),
            ),
        )

        val notificationManager = target.getSystemService(NotificationManager::class.java)
        val exactPcm = VoskKeywordRecognizerInstrumentedTest.readWavPcm16Mono(
            instrumentation.context.assets.open("speech/exact_phrase.wav"),
        ) + ShortArray(24_000)

        var activity: ActivityScenario<MainActivity>? = null
        try {
            val saved = testRepository.saveSecretSosPhrase("Blue Falcon River")
            assertTrue(saved.isValid)
            testRepository.setSecretSosEnabled(true)

            // Verify SharedPreferences XML on disk never stores plaintext phrase.
            val prefsFile = File(target.applicationInfo.dataDir, "shared_prefs/secure_state.xml")
            assertTrue(prefsFile.exists())
            val prefsXml = prefsFile.readText()
            assertFalse(prefsXml.contains("blue", ignoreCase = true))
            assertFalse(prefsXml.contains("falcon", ignoreCase = true))
            assertFalse(prefsXml.contains("river", ignoreCase = true))

            runBlocking {
                testRepository.saveExplicitMicrophoneConsent(true)
                testRepository.saveMonitoringPreference(true)
            }

            activity = ActivityScenario.launch(MainActivity::class.java)
            activity.onActivity { MonitoringService.start(it) }
            assertTrue(
                "Expected ACTIVE status, got ${MonitorStateBus.status} (${MonitorStateBus.message})",
                awaitCondition(20_000) { MonitorStateBus.status == MonitorStatus.ACTIVE },
            )
            assertTrue(
                "Keyword recognizer not ready. status=${MonitorStateBus.status}, msg=${MonitorStateBus.message}, " +
                    "instance=${MonitoringService.activeInstanceForTesting != null}, " +
                    "stage=${MonitoringService.activeInstanceForTesting?.keywordWorkerStageForTest()}",
                awaitCondition(60_000) {
                    MonitoringService.activeInstanceForTesting?.isKeywordRecognizerReadyForTest() == true
                },
            )

            // 1. Trigger Secret SOS and cancel via "I'm safe" -> monitoring continues, no backend call.
            val service = MonitoringService.activeInstanceForTesting!!
            service.feedKeywordAudioForTest(exactPcm)

            val verifyNotification = awaitNotification(notificationManager, 15_000, 4101)
            assertNotNull(verifyNotification)
            val extras = verifyNotification!!.extras
            val title = extras.getString(Notification.EXTRA_TITLE).orEmpty()
            val text = extras.getCharSequence(Notification.EXTRA_TEXT)?.toString().orEmpty()
            assertFalse(title.contains("blue", ignoreCase = true))
            assertFalse(title.contains("falcon", ignoreCase = true))
            assertFalse(text.contains("blue", ignoreCase = true))
            assertFalse(text.contains("falcon", ignoreCase = true))
            val actionTitles = verifyNotification.actions?.map { it.title?.toString().orEmpty() }.orEmpty()
            assertTrue("I'm safe" in actionTitles)
            assertTrue("Send alert now" in actionTitles)

            PendingIntent.getService(
                target,
                9_201,
                Intent(target, MonitoringService::class.java).setAction(MonitoringService.ACTION_DECISION_SAFE),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            ).send()

            assertTrue(awaitCondition(10_000) {
                notificationManager.activeNotifications.none { it.id == 4101 } && !service.isAlertPendingForTest()
            })
            assertEquals(MonitorStatus.ACTIVE, MonitorStateBus.status)
            assertEquals(0, server.requestCount)

            // 2. Background app (simulating locked/off-screen background operation) and confirm SOS delivery.
            instrumentation.uiAutomation.performGlobalAction(AccessibilityService.GLOBAL_ACTION_HOME)
            assertTrue(awaitCondition(5_000) { MonitorStateBus.status == MonitorStatus.ACTIVE })

            service.resetKeywordMatcherForTest()
            service.feedKeywordAudioForTest(exactPcm)

            val backgroundNotification = awaitNotification(notificationManager, 15_000, 4101)
            assertNotNull(backgroundNotification)

            PendingIntent.getService(
                target,
                9_202,
                Intent(target, MonitoringService::class.java).setAction(MonitoringService.ACTION_DECISION_SEND),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            ).send()

            val recorded = server.takeRequest(15, TimeUnit.SECONDS)
            assertNotNull(recorded)
            assertEquals("POST", recorded!!.method)
            assertEquals("/api/v1/emergencies", recorded.path)
            val requestBody = recorded.body.readUtf8()
            assertFalse(requestBody.contains("blue", ignoreCase = true))
            assertFalse(requestBody.contains("falcon", ignoreCase = true))
            assertFalse(requestBody.contains("river", ignoreCase = true))
            val json = JsonParser.parseString(requestBody).asJsonObject
            assertEquals("secret_sos_keyword", json.getAsJsonObject("detection").get("classification").asString)
            assertEquals("CRITICAL", json.getAsJsonObject("detection").get("risk_level").asString)
        } finally {
            MonitoringService.stop(target)
            awaitCondition(10_000) { MonitorStateBus.status == MonitorStatus.OFF }
            activity?.close()
            testRepository.clearSecretSosPhrase()
            runBlocking {
                testRepository.saveMonitoringPreference(false)
                testRepository.saveExplicitMicrophoneConsent(false)
            }
            graph.repositoryOverride = null
            runCatching { server.shutdown() }
        }
    }

    private fun awaitNotification(
        manager: NotificationManager,
        timeoutMs: Long,
        id: Int,
    ): Notification? {
        val deadline = SystemClock.uptimeMillis() + timeoutMs
        while (SystemClock.uptimeMillis() < deadline) {
            val found = manager.activeNotifications.firstOrNull { it.id == id }?.notification
            if (found != null) return found
            SystemClock.sleep(100)
        }
        return manager.activeNotifications.firstOrNull { it.id == id }?.notification
    }

    private fun awaitCondition(timeoutMs: Long, predicate: () -> Boolean): Boolean {
        val deadline = SystemClock.uptimeMillis() + timeoutMs
        while (SystemClock.uptimeMillis() < deadline) {
            if (predicate()) return true
            SystemClock.sleep(100)
        }
        return predicate()
    }
}
