package com.hushguard.android.ai

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin

class AudioFeatureExtractorTest {
    @Test
    fun featuresMatchPythonReferenceForDeterministicChirp() {
        val input = FloatArray(AudioFeatureExtractor.WINDOW_SAMPLES) { index ->
            val time = index.toDouble() / AudioFeatureExtractor.SAMPLE_RATE
            val envelope = 0.55 + 0.45 * sin(2.0 * PI * 2.0 * time)
            val phase = 2.0 * PI * (210.0 * time + 80.0 * time * time)
            (envelope * (0.22 * sin(phase) + 0.08 * sin(2.0 * PI * 630.0 * time) + 0.03 * sin(2.0 * PI * 1_600.0 * time))).toFloat()
        }
        val features = AudioFeatureExtractor.extract(input)

        // Reference values come from ai-engine's preprocess_audio + extract_features
        // (NumPy 2.2.6, SciPy 1.16.3, librosa 1.0.1) on the same 16 kHz chirp;
        // tolerance covers float32/FFT implementation drift.
        listOf(
            0 to 1.4762645f,
            1_068 to 0.95006907f,
            1_340 to 1.3691988f,
            3_830 to 1.9899089f,
            8_063 to 0.86861014f,
        ).forEach { (index, expected) -> assertEquals("log-Mel feature $index", expected, features.mel[index], 0.03f) }
        listOf(
            1_000 to 0.21601598f,
            6_000 to 0.24151368f,
            11_000 to 0.02253331f,
            15_119 to -0.3161895f,
        ).forEach { (index, expected) -> assertEquals("MFCC feature $index", expected, features.mfcc[index], 0.01f) }
    }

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
