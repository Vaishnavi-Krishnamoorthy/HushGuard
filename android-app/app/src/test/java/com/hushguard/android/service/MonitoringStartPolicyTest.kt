package com.hushguard.android.service

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class MonitoringStartPolicyTest {
    @Test
    fun monitoringRequiresSavedPreferenceConsentAndBothVisibleServicePermissions() {
        assertTrue(canResumeMicrophoneMonitoring(true, true, true, true))
        assertFalse(canResumeMicrophoneMonitoring(false, true, true, true))
        assertFalse(canResumeMicrophoneMonitoring(true, false, true, true))
        assertFalse(canResumeMicrophoneMonitoring(true, true, false, true))
        assertFalse(canResumeMicrophoneMonitoring(true, true, true, false))
    }
}
