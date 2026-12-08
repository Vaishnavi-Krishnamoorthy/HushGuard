package com.hushguard.android

import android.Manifest
import android.accessibilityservice.AccessibilityService
import android.app.PendingIntent
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.SystemClock
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import androidx.test.platform.app.InstrumentationRegistry
import com.hushguard.android.data.local.LocalDatabase
import com.hushguard.android.data.local.SessionMetadataEntity
import com.hushguard.android.data.security.SecureStore
import com.hushguard.android.service.LocationSharingService
import com.hushguard.android.service.MonitoringService
import com.hushguard.android.service.MonitorStateBus
import com.hushguard.android.service.MonitorStatus
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SecurityAndServiceInstrumentedTest {
    @Test
    fun tokensRoundTripThroughKeystoreAndRoomRowsAreEncrypted() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val secureStore = SecureStore(context)
        val tokenKey = "instrumented_test_token"
        secureStore.put(tokenKey, "sensitive-token-value")
        assertEquals("sensitive-token-value", secureStore.get(tokenKey))
        secureStore.remove(tokenKey)

        val database = LocalDatabase.open(context, secureStore.databasePassphrase())
        val record = SessionMetadataEntity(userId = "u-1", email = "private.user@example.test", displayName = "Private", emailVerified = true, cachedAtEpochMs = 1L)
        runBlocking {
            database.dao().saveSessionMetadata(record)
            assertEquals(record, database.dao().sessionMetadata())
        }
        database.close()

        val rawBytes = context.getDatabasePath("hushguard-secure.db").readBytes()
        val rawText = rawBytes.toString(Charsets.ISO_8859_1)
        assertFalse(rawText.contains("private.user@example.test"))
    }

    @Test
    fun foregroundServicesAreNotExportedAndDeclareTheirServiceTypes() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val monitoring = context.packageManager.getServiceInfo(ComponentName(context, MonitoringService::class.java), PackageManager.GET_META_DATA)
        val location = context.packageManager.getServiceInfo(ComponentName(context, LocationSharingService::class.java), PackageManager.GET_META_DATA)

        assertFalse(monitoring.exported)
        assertFalse(location.exported)
        assertTrue(monitoring.foregroundServiceType and ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE != 0)
        assertTrue(location.foregroundServiceType and ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION != 0)
        val requested = context.packageManager.getPackageInfo(context.packageName, PackageManager.GET_PERMISSIONS).requestedPermissions.orEmpty().toSet()
        assertTrue(Manifest.permission.RECORD_AUDIO in requested)
        assertTrue(Manifest.permission.ACCESS_FINE_LOCATION in requested)
        assertTrue(Manifest.permission.POST_NOTIFICATIONS in requested)
    }

    @Test
    fun microphoneMonitoringStaysActiveInBackgroundAndNotificationStopPersistsOptOut() {
        val target = ApplicationProvider.getApplicationContext<Context>()
        val instrumentation = InstrumentationRegistry.getInstrumentation()
        instrumentation.uiAutomation.grantRuntimePermission(target.packageName, Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) {
            instrumentation.uiAutomation.grantRuntimePermission(target.packageName, Manifest.permission.POST_NOTIFICATIONS)
        }
        val repository = (target.applicationContext as HushGuardApplication).graph.repository
        runBlocking {
            repository.saveExplicitMicrophoneConsent(true)
            repository.saveMonitoringPreference(true)
        }

        val activity = ActivityScenario.launch(MainActivity::class.java)
        try {
            activity.onActivity { MonitoringService.start(it) }
            assertTrue(awaitState(20_000) { MonitorStateBus.status == MonitorStatus.ACTIVE })
            instrumentation.uiAutomation.performGlobalAction(AccessibilityService.GLOBAL_ACTION_HOME)
            assertTrue(awaitState(5_000) { MonitorStateBus.status == MonitorStatus.ACTIVE })

            val stopIntent = Intent(target, MonitoringService::class.java).setAction(MonitoringService.ACTION_STOP)
            val stopPendingIntent = PendingIntent.getService(
                target,
                9_101,
                stopIntent,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            stopPendingIntent.send()
            assertTrue(awaitState(10_000) { MonitorStateBus.status == MonitorStatus.OFF })
            assertFalse(runBlocking { repository.monitoringPreference() })
        } finally {
            MonitoringService.stop(target)
            activity.close()
            runBlocking {
                repository.saveMonitoringPreference(false)
                repository.saveExplicitMicrophoneConsent(false)
            }
        }
    }

    private fun awaitState(timeoutMs: Long, predicate: () -> Boolean): Boolean {
        val deadline = SystemClock.uptimeMillis() + timeoutMs
        while (SystemClock.uptimeMillis() < deadline) {
            if (predicate()) return true
            SystemClock.sleep(100)
        }
        return predicate()
    }
}
