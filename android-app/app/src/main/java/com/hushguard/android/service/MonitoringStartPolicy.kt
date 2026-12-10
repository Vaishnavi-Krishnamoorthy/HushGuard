package com.hushguard.android.service

/** Guards microphone-service starts and sticky restarts with the user's saved opt-in. */
internal fun canResumeMicrophoneMonitoring(
    monitoringEnabled: Boolean,
    explicitConsent: Boolean,
    microphonePermissionGranted: Boolean,
    notificationPermissionGranted: Boolean,
): Boolean = monitoringEnabled && explicitConsent && microphonePermissionGranted && notificationPermissionGranted
