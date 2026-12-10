package com.hushguard.android.service

import com.hushguard.android.ai.AudioFeatureExtractor
import com.hushguard.android.ai.RiskAssessment
import com.hushguard.android.ai.VoskKeywordRecognizer
import com.hushguard.android.data.api.DetectionDto
import java.time.Instant

/** Represents an on-device distress or Secret SOS keyword detection awaiting user verification. */
sealed class EmergencyTrigger {
    abstract fun toDetection(timestampIso: String = Instant.now().toString()): DetectionDto
    abstract fun verificationTitle(): String
    abstract fun verificationMessage(): String

    data class Acoustic(val assessment: RiskAssessment) : EmergencyTrigger() {
        override fun toDetection(timestampIso: String) = DetectionDto(
            timestamp = timestampIso,
            classification = assessment.classification,
            confidence = assessment.confidence,
            riskScore = assessment.riskScore,
            riskLevel = assessment.riskLevel,
            events = assessment.detectedEvents.ifEmpty { listOf(assessment.classification) },
            modelVersion = AudioFeatureExtractor.MODEL_VERSION,
        )

        override fun verificationTitle(): String = "Distress pattern needs confirmation"

        override fun verificationMessage(): String =
            "${assessment.riskLevel} · ${assessment.detectedEvents.joinToString().take(90)}. Sending in 15 seconds unless cancelled."
    }

    data object SecretKeyword : EmergencyTrigger() {
        const val CLASSIFICATION = "secret_sos_keyword"
        const val RISK_LEVEL = "CRITICAL"

        override fun toDetection(timestampIso: String) = DetectionDto(
            timestamp = timestampIso,
            classification = CLASSIFICATION,
            confidence = 1.0f,
            riskScore = 1.0f,
            riskLevel = RISK_LEVEL,
            events = listOf(CLASSIFICATION),
            modelVersion = VoskKeywordRecognizer.MODEL_VERSION,
        )

        override fun verificationTitle(): String = "Voice SOS trigger needs confirmation"

        override fun verificationMessage(): String =
            "CRITICAL · Voice SOS trigger detected. Sending in 15 seconds unless cancelled."
    }
}
