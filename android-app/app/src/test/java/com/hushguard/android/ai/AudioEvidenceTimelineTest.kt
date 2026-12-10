package com.hushguard.android.ai

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AudioEvidenceTimelineTest {
    @Test
    fun monitoringWindowsUseCapturedSampleRangesAtTheHalfSecondHop() {
        val first = AudioEvidenceTimeline.latestWindow(32_000L)
        val second = AudioEvidenceTimeline.latestWindow(40_000L)
        val third = AudioEvidenceTimeline.latestWindow(48_000L)

        assertEquals(AudioEvidenceInterval(0L, 32_000L), first)
        assertEquals(AudioEvidenceInterval(8_000L, 40_000L), second)
        assertEquals(AudioEvidenceInterval(16_000L, 48_000L), third)
    }

    @Test
    fun timelineRejectsAWindowBeforeTwoSecondsHaveBeenCaptured() {
        assertTrue(runCatching { AudioEvidenceTimeline.latestWindow(31_999L) }.isFailure)
    }
}
