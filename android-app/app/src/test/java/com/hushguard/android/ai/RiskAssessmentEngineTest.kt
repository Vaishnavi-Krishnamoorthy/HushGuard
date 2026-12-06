package com.hushguard.android.ai

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RiskAssessmentEngineTest {
    @Test
    fun aSingleScreamDoesNotTriggerAnEmergency() {
        val result = RiskAssessmentEngine().evaluate(prediction("screaming", 0.99f, 1_000L))

        assertEquals("ELEVATED", result.riskLevel)
        assertFalse(result.shouldAlert)
        assertEquals("ASSESS", result.pipelineStage)
    }

    @Test
    fun repeatedHighConfidenceDistressAcrossWindowsCanTrigger() {
        val engine = RiskAssessmentEngine()
        engine.evaluate(prediction("screaming", 0.99f, 1_000L))
        val result = engine.evaluate(prediction("screaming", 0.98f, 1_500L))

        assertTrue(result.shouldAlert)
        assertEquals("ALERT", result.pipelineStage)
        assertTrue(result.riskLevel == "HIGH" || result.riskLevel == "CRITICAL")
    }

    @Test
    fun benignAndSilentWindowsDoNotTriggerAlerts() {
        val engine = RiskAssessmentEngine()
        val benign = engine.evaluate(prediction("normal_speech", 0.95f, 1_000L))
        val silence = engine.evaluate(prediction("silence", 0.99f, 1_500L, nearSilent = true))

        assertFalse(benign.shouldAlert)
        assertFalse(silence.shouldAlert)
    }

    private fun prediction(label: String, confidence: Float, at: Long, nearSilent: Boolean = false) =
        WindowPrediction(
            classification = label,
            confidence = confidence,
            probabilities = mapOf(label to confidence),
            features = AudioFeatureExtractor.InferenceFeatures(
                mel = FloatArray(64 * 126),
                mfcc = FloatArray(3 * 40 * 126),
                prepared = AudioFeatureExtractor.PreparedSignal(
                    waveform = FloatArray(AudioFeatureExtractor.WINDOW_SAMPLES),
                    rawWaveform = FloatArray(AudioFeatureExtractor.WINDOW_SAMPLES),
                    rawRms = if (nearSilent) 0f else 0.1f,
                    rawDbfs = if (nearSilent) -120f else -20f,
                    noiseFloorRms = 0f,
                    nearSilent = nearSilent,
                ),
                vad = AudioFeatureExtractor.VadSummary(!nearSilent, !nearSilent, if (nearSilent) 0f else 0.3f, if (nearSilent) 0f else 0.2f, -20f, -10f, 2f),
            ),
            timestamp = at,
        )
}
