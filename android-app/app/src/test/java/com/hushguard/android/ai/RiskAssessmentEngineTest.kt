package com.hushguard.android.ai

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class RiskAssessmentEngineTest {
    @Test
    fun androidLabelsMatchTheThirteenClassModelContractInOrder() {
        assertEquals(
            listOf(
                "normal_speech", "whispering", "shouting", "screaming", "crying", "agitated_speech",
                "laughing", "sharp_impacts", "door_slamming", "glass_breaking", "background_noise",
                "vehicle_noise", "silence",
            ),
            OnnxDistressClassifier.LABELS,
        )
        assertEquals("1.0.0", AudioFeatureExtractor.MODEL_VERSION)
    }

    @Test
    fun oneScreamAcrossOverlappingWindowsRemainsOneEpisode() {
        val engine = RiskAssessmentEngine()

        val results = listOf(
            engine.evaluate(prediction("screaming", 0.99f, 2_000L, 0L, 32_000L)),
            engine.evaluate(prediction("screaming", 0.98f, 2_500L, 8_000L, 40_000L)),
            engine.evaluate(prediction("screaming", 0.99f, 3_000L, 16_000L, 48_000L)),
        )

        assertTrue(results.all { !it.shouldAlert })
        assertTrue(results.all { it.riskLevel == "ELEVATED" })
    }

    @Test
    fun adjacentWindowsOfOneContinuousScreamDoNotConfirmMultipleEvents() {
        val engine = RiskAssessmentEngine()

        engine.evaluate(prediction("screaming", 0.99f, 2_000L, 0L, 32_000L))
        val adjacent = engine.evaluate(prediction("screaming", 0.99f, 4_000L, 32_000L, 64_000L))

        assertFalse(adjacent.shouldAlert)
        assertEquals("ELEVATED", adjacent.riskLevel)
    }

    @Test
    fun changingDistressClassWithoutQuietBoundaryDoesNotStartAnotherEpisode() {
        val engine = RiskAssessmentEngine()

        engine.evaluate(prediction("screaming", 0.99f, 2_000L, 0L, 32_000L))
        val changedClass = engine.evaluate(prediction("glass_breaking", 0.99f, 4_000L, 32_000L, 64_000L))

        assertFalse(changedClass.shouldAlert)
    }

    @Test
    fun fullQuietIntervalThenNewScreamCanConfirmASeparateEpisode() {
        val engine = RiskAssessmentEngine()

        engine.evaluate(prediction("screaming", 0.99f, 2_000L, 0L, 32_000L))
        engine.evaluate(prediction("silence", 0.99f, 4_000L, 32_000L, 64_000L, nearSilent = true))
        val newEpisode = engine.evaluate(prediction("screaming", 0.99f, 6_000L, 64_000L, 96_000L))

        assertTrue(newEpisode.shouldAlert)
        assertEquals("ALERT", newEpisode.pipelineStage)
        assertTrue(newEpisode.riskLevel == "HIGH" || newEpisode.riskLevel == "CRITICAL")
    }

    @Test
    fun distressWindowPartiallyOverlappingQuietIntervalCannotStartNewEpisode() {
        val engine = RiskAssessmentEngine()

        engine.evaluate(prediction("screaming", 0.99f, 2_000L, 0L, 32_000L))
        engine.evaluate(prediction("silence", 0.99f, 4_000L, 32_000L, 64_000L, nearSilent = true))
        val overlapping = engine.evaluate(prediction("screaming", 0.99f, 5_500L, 56_000L, 88_000L))

        assertFalse(overlapping.shouldAlert)
        assertEquals("ELEVATED", overlapping.riskLevel)
    }

    @Test
    fun distressWindowStartingExactlyAtQuietEndMayStartNewEpisode() {
        val engine = RiskAssessmentEngine()

        engine.evaluate(prediction("screaming", 0.99f, 2_000L, 0L, 32_000L))
        engine.evaluate(prediction("silence", 0.99f, 4_000L, 32_000L, 64_000L, nearSilent = true))
        val exactBoundary = engine.evaluate(prediction("screaming", 0.99f, 6_000L, 64_000L, 96_000L))

        assertTrue(exactBoundary.shouldAlert)
    }

    @Test
    fun isolatedShoutImpactAndDoorSlamAreSuppressed() {
        listOf("shouting", "sharp_impacts", "door_slamming").forEach { label ->
            val result = RiskAssessmentEngine().evaluate(prediction(label, 0.99f, 2_000L, 0L, 32_000L))
            assertFalse("$label must not independently trigger", result.shouldAlert)
            assertTrue(result.riskLevel == "ELEVATED" || result.riskLevel == "LOW")
        }
    }

    @Test
    fun nearSilentWindowWithVadActivityDoesNotEstablishCessation() {
        val engine = RiskAssessmentEngine()

        engine.evaluate(prediction("screaming", 0.99f, 2_000L, 0L, 32_000L))
        val active = engine.evaluate(prediction("screaming", 0.99f, 4_000L, 32_000L, 64_000L, nearSilent = true, hasActivity = true))
        val stillSameEpisode = engine.evaluate(prediction("screaming", 0.99f, 6_000L, 64_000L, 96_000L))

        assertEquals(0.64f, active.riskScore, 0.001f)
        assertFalse(active.shouldAlert)
        assertFalse(stillSameEpisode.shouldAlert)
    }

    @Test
    fun oldRiskHistoryExpiresAndResetClearsEpisodeState() {
        val engine = RiskAssessmentEngine()
        engine.evaluate(prediction("screaming", 0.99f, 2_000L, 0L, 32_000L))
        engine.evaluate(prediction("silence", 0.99f, 4_000L, 32_000L, 64_000L, nearSilent = true))
        val afterHistoryHorizon = engine.evaluate(prediction("screaming", 0.99f, 20_000L, 320_000L, 352_000L))
        assertFalse(afterHistoryHorizon.shouldAlert)

        engine.reset()
        val afterReset = engine.evaluate(prediction("screaming", 0.99f, 22_000L, 352_000L, 384_000L))
        assertFalse(afterReset.shouldAlert)
        assertEquals("ELEVATED", afterReset.riskLevel)
    }

    @Test
    fun benignAndSilentWindowsDoNotTriggerAlerts() {
        val engine = RiskAssessmentEngine()
        val benign = engine.evaluate(prediction("normal_speech", 0.95f, 2_000L, 0L, 32_000L))
        val silence = engine.evaluate(prediction("silence", 0.99f, 2_500L, 8_000L, 40_000L, nearSilent = true))

        assertFalse(benign.shouldAlert)
        assertFalse(silence.shouldAlert)
    }

    @Test
    fun invalidOrExcessiveEvidenceIntervalsAreRejected() {
        val reversed = prediction("screaming", 0.99f, 2_000L, 32_000L, 0L)
        val oversized = prediction("screaming", 0.99f, 2_000L, 0L, 32_001L)

        listOf(reversed, oversized).forEach { candidate ->
            assertTrue(runCatching { RiskAssessmentEngine().evaluate(candidate) }.isFailure)
        }
    }

    private fun prediction(
        label: String,
        confidence: Float,
        at: Long,
        evidenceStart: Long,
        evidenceEnd: Long,
        nearSilent: Boolean = false,
        hasActivity: Boolean = !nearSilent,
    ) = WindowPrediction(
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
            vad = AudioFeatureExtractor.VadSummary(hasActivity, hasActivity, if (hasActivity) 0.3f else 0f, if (hasActivity) 0.2f else 0f, -20f, -10f, 2f),
        ),
        timestamp = at,
        evidenceStartSample = evidenceStart,
        evidenceEndSample = evidenceEnd,
    )
}
