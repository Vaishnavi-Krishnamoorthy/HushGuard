package com.hushguard.android.service

import com.google.gson.Gson
import com.google.gson.JsonParser
import com.hushguard.android.ai.AudioFeatureExtractor
import com.hushguard.android.ai.RiskAssessment
import com.hushguard.android.ai.VoskKeywordRecognizer
import com.hushguard.android.data.api.EmergencyCreateRequest
import com.hushguard.android.data.api.HushGuardApi
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory

class SecretSosWorkflowTest {

    @Test
    fun secretKeywordTriggerNeverExposesPhraseInNotificationOrApiPayload() = runBlocking {
        val secretPhrase = "blue falcon river"
        val trigger = EmergencyTrigger.SecretKeyword

        val title = trigger.verificationTitle()
        val message = trigger.verificationMessage()
        assertFalse(title.contains("blue", ignoreCase = true))
        assertFalse(title.contains("falcon", ignoreCase = true))
        assertFalse(title.contains("river", ignoreCase = true))
        assertFalse(message.contains("blue", ignoreCase = true))
        assertFalse(message.contains("falcon", ignoreCase = true))
        assertFalse(message.contains("river", ignoreCase = true))
        assertTrue(message.contains("15 seconds"))

        val detection = trigger.toDetection("2026-12-10T08:00:00Z")
        assertEquals("secret_sos_keyword", detection.classification)
        assertEquals("CRITICAL", detection.riskLevel)
        assertEquals(1.0f, detection.confidence, 0.0001f)
        assertEquals(1.0f, detection.riskScore, 0.0001f)
        assertEquals(listOf("secret_sos_keyword"), detection.events)
        assertEquals(VoskKeywordRecognizer.MODEL_VERSION, detection.modelVersion)

        MockWebServer().use { server ->
            server.enqueue(
                MockResponse().setResponseCode(201).setBody(
                    """
                    {
                      "id": "evt-secret-1",
                      "source": "mobile_app",
                      "source_event_id": "src-1",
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
            val api = Retrofit.Builder()
                .baseUrl(server.url("/"))
                .addConverterFactory(GsonConverterFactory.create(Gson()))
                .build()
                .create(HushGuardApi::class.java)

            val created = api.createEmergency(
                "idem-secret-1",
                EmergencyCreateRequest(
                    sourceEventId = "src-1",
                    occurredAt = "2026-12-10T08:00:00Z",
                    detection = detection,
                    location = null,
                ),
            )

            assertEquals("evt-secret-1", created.id)
            assertEquals("OPEN", created.status)

            val recorded = server.takeRequest()
            val body = recorded.body.readUtf8()
            assertFalse(body.contains(secretPhrase, ignoreCase = true))
            assertFalse(body.contains("falcon", ignoreCase = true))
            val json = JsonParser.parseString(body).asJsonObject
            assertEquals("mobile_app", json.get("source").asString)
            assertEquals("secret_sos_keyword", json.getAsJsonObject("detection").get("classification").asString)
            assertEquals("CRITICAL", json.getAsJsonObject("detection").get("risk_level").asString)
        }
    }

    @Test
    fun acousticTriggerPreservesExistingDetectionAndNotificationFormat() {
        val assessment = RiskAssessment(
            classification = "screaming",
            confidence = 0.91f,
            riskScore = 0.87f,
            riskLevel = "CRITICAL",
            detectedEvents = listOf("screaming", "shouting"),
            shouldAlert = true,
            secondaryAssessmentRequired = false,
            pipelineStage = "ALERT",
        )
        val trigger = EmergencyTrigger.Acoustic(assessment)
        val detection = trigger.toDetection("2026-12-10T08:00:00Z")

        assertEquals("screaming", detection.classification)
        assertEquals(AudioFeatureExtractor.MODEL_VERSION, detection.modelVersion)
        assertEquals(listOf("screaming", "shouting"), detection.events)
        assertEquals("Distress pattern needs confirmation", trigger.verificationTitle())
        assertTrue(trigger.verificationMessage().contains("CRITICAL"))
        assertTrue(trigger.verificationMessage().contains("screaming"))
    }
}
