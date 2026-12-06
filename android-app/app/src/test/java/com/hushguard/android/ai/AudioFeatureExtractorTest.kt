package com.hushguard.android.ai

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin

class AudioFeatureExtractorTest {
    @Test
    fun silentWindowProducesFiniteContractShapedFeatures() {
        val features = AudioFeatureExtractor.extract(FloatArray(AudioFeatureExtractor.WINDOW_SAMPLES))

        assertEquals(64 * 126, features.mel.size)
        assertEquals(3 * 40 * 126, features.mfcc.size)
        assertTrue(features.mel.all(Float::isFinite))
        assertTrue(features.mfcc.all(Float::isFinite))
        assertTrue(features.prepared.nearSilent)
        assertFalse(features.vad.hasActivity)
    }

    @Test
    fun preprocessingClampsInputAndLimitsOutputPeak() {
        val input = FloatArray(AudioFeatureExtractor.WINDOW_SAMPLES) { index ->
            (0.3 * sin(2.0 * PI * 440.0 * index / AudioFeatureExtractor.SAMPLE_RATE)).toFloat()
        }
        input[0] = Float.NaN
        input[1] = 2f

        val prepared = AudioFeatureExtractor.preprocess(input)

        assertFalse(prepared.nearSilent)
        assertTrue(prepared.waveform.all(Float::isFinite))
        assertTrue(prepared.waveform.maxOf { kotlin.math.abs(it) } <= 0.98001f)
    }
}
