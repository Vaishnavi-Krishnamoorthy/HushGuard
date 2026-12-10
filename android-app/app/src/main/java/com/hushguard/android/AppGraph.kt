package com.hushguard.android

import android.content.Context
import androidx.annotation.VisibleForTesting
import com.hushguard.android.data.api.ApiFactory
import com.hushguard.android.data.local.LocalDatabase
import com.hushguard.android.data.repository.HushGuardRepository
import com.hushguard.android.data.security.SecureStore
import com.hushguard.android.location.DeviceLocationProvider

class AppGraph(context: Context) {
    private val appContext = context.applicationContext
    val secureStore by lazy { SecureStore(appContext) }
    val database by lazy { LocalDatabase.open(appContext, secureStore.databasePassphrase()) }
    val api by lazy { ApiFactory.create(secureStore) }
    private val defaultRepository by lazy { HushGuardRepository(api, database.dao(), secureStore) }
    @Volatile
    @VisibleForTesting
    internal var repositoryOverride: HushGuardRepository? = null
    val repository: HushGuardRepository
        get() = repositoryOverride ?: defaultRepository
    val locationProvider by lazy { DeviceLocationProvider(appContext) }
}

class HushGuardApplication : android.app.Application() {
    val graph: AppGraph by lazy { AppGraph(this) }

    override fun onCreate() {
        super.onCreate()
        // Loads the SQLCipher native library before Room opens the encrypted cache.
        System.loadLibrary("sqlcipher")
    }
}
