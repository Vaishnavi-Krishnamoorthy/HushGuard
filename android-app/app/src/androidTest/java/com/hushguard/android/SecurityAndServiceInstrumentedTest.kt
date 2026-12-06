package com.hushguard.android

import android.Manifest
import android.content.ComponentName
import android.content.Context
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import androidx.test.core.app.ApplicationProvider
import com.hushguard.android.data.local.LocalDatabase
import com.hushguard.android.data.local.SessionMetadataEntity
import com.hushguard.android.data.security.SecureStore
import com.hushguard.android.service.LocationSharingService
import com.hushguard.android.service.MonitoringService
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
}
