package com.hushguard.android.ai

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.abs

class KeywordAudioNormalizerTest {

    @Test
    fun silenceBelowNoiseFloorIsNotAmplified() {
        val silence = ShortArray(400) { if (it % 2 == 0) 30 else -30 } // rms ~ 0.0009
        val out = KeywordAudioNormalizer.normalizeForSpeech(silence, silence.size)
        assertEquals(silence.toList(), out.toList())
    }

    @Test
    fun softSpeechIsBoostedWithoutClipping() {
        // Peak ~1500 (~0.045), RMS ~1000 (~0.030)
        val soft = ShortArray(400) { if (it % 2 == 0) 1000 else -1000 }
        val out = KeywordAudioNormalizer.normalizeForSpeech(soft, soft.size)
        val outPeak = out.maxOf { abs(it.toInt()) }
        assertTrue("Expected soft speech gain boost, peak was $outPeak", outPeak in 2400..3000)
        assertTrue(outPeak <= (0.85 * Short.MAX_VALUE).toInt() + 1)
    }

    @Test
    fun normalOrLoudSpeechIsLeftUntouched() {
        val loud = ShortArray(400) { if (it % 2 == 0) 6000 else -6000 } // rms ~ 0.18
        val out = KeywordAudioNormalizer.normalizeForSpeech(loud, loud.size)
        assertEquals(loud.toList(), out.toList())
    }
}
