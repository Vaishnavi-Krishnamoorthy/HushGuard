package com.hushguard.android.location

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.location.Location
import android.os.Looper
import androidx.core.content.ContextCompat
import com.google.android.gms.location.CurrentLocationRequest
import com.google.android.gms.location.LocationCallback
import com.google.android.gms.location.LocationRequest
import com.google.android.gms.location.LocationResult
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.suspendCancellableCoroutine
import com.google.android.gms.tasks.CancellationTokenSource
import kotlin.coroutines.resume

class DeviceLocationProvider(context: Context) {
    private val appContext = context.applicationContext
    private val client = LocationServices.getFusedLocationProviderClient(appContext)

    fun hasPermission(): Boolean =
        ContextCompat.checkSelfPermission(appContext, Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            ContextCompat.checkSelfPermission(appContext, Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED

    suspend fun current(): Location? {
        check(hasPermission()) { "Location permission has not been granted." }
        val request = CurrentLocationRequest.Builder()
            .setPriority(Priority.PRIORITY_HIGH_ACCURACY)
            .setMaxUpdateAgeMillis(5_000)
            .setDurationMillis(15_000)
            .build()
        return suspendCancellableCoroutine { continuation ->
            val token = CancellationTokenSource()
            continuation.invokeOnCancellation { token.cancel() }
            try {
                requestCurrentLocation(request, token, continuation)
            } catch (error: SecurityException) {
                if (continuation.isActive) continuation.resumeWith(Result.failure(error))
            }
        }
    }

    @SuppressLint("MissingPermission")
    private fun requestCurrentLocation(
        request: CurrentLocationRequest,
        token: CancellationTokenSource,
        continuation: kotlinx.coroutines.CancellableContinuation<Location?>,
    ) {
        check(hasPermission()) { "Location permission has not been granted." }
        client.getCurrentLocation(request, token.token)
            .addOnSuccessListener { location -> if (continuation.isActive) continuation.resume(location) }
            .addOnFailureListener { error -> if (continuation.isActive) continuation.resumeWith(Result.failure(error)) }
    }

    @SuppressLint("MissingPermission")
    fun updates(intervalMs: Long = 30_000): Flow<Location> = callbackFlow {
        check(hasPermission()) { "Location permission has not been granted." }
        val request = LocationRequest.Builder(Priority.PRIORITY_BALANCED_POWER_ACCURACY, intervalMs)
            .setMinUpdateIntervalMillis(intervalMs / 2)
            .setWaitForAccurateLocation(false)
            .build()
        val callback = object : LocationCallback() {
            override fun onLocationResult(result: LocationResult) {
                result.lastLocation?.let { trySend(it) }
            }
        }
        try {
            check(hasPermission()) { "Location permission has not been granted." }
            client.requestLocationUpdates(request, callback, Looper.getMainLooper())
                .addOnFailureListener { close(it) }
        } catch (error: SecurityException) {
            close(error)
        }
        awaitClose { client.removeLocationUpdates(callback) }
    }
}
