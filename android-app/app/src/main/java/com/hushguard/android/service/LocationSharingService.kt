package com.hushguard.android.service

import android.Manifest
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.ServiceCompat
import androidx.core.content.ContextCompat
import com.hushguard.android.HushGuardApplication
import com.hushguard.android.MainActivity
import com.hushguard.android.R
import com.hushguard.android.data.api.CoordinateDto
import com.hushguard.android.location.DeviceLocationProvider
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.launch
import java.time.Instant

/** Visible location foreground service for an explicitly created active sharing session. */
class LocationSharingService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var updates: Job? = null
    private var sessionId: String? = null
    private var eventId: String? = null

    override fun onCreate() {
        super.onCreate()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            getSystemService(NotificationManager::class.java).createNotificationChannel(
                NotificationChannel(CHANNEL, "Live location sharing", NotificationManager.IMPORTANCE_LOW).apply {
                    description = "Visible status while a selected emergency location share is active."
                    setShowBadge(false)
                },
            )
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) { stopSharing(); stopSelf(); return START_NOT_STICKY }
        sessionId = intent?.getStringExtra(EXTRA_SESSION_ID)
        eventId = intent?.getStringExtra(EXTRA_EVENT_ID)
        ServiceCompat.startForeground(this, NOTIFICATION_ID, notification(), ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
        if (updates?.isActive != true) updates = scope.launch { uploadUpdates() }
        return START_STICKY
    }

    private suspend fun uploadUpdates() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_COARSE_LOCATION) != PackageManager.PERMISSION_GRANTED &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.ACCESS_FINE_LOCATION) != PackageManager.PERMISSION_GRANTED) {
            stopSharing(); stopSelf(); return
        }
        val graph = (application as HushGuardApplication).graph
        val id = sessionId ?: run { stopSelf(); return }
        val event = eventId ?: run { stopSelf(); return }
        try {
            require(graph.repository.consents().any { it.consentType == "LIVE_LOCATION" && it.granted }) { "LIVE_LOCATION consent is no longer granted." }
            DeviceLocationProvider(this).updates(30_000).collect { location ->
                if (sessionId != id) return@collect
                graph.repository.reportLocation(
                    CoordinateDto(location.latitude, location.longitude, location.accuracy, Instant.now().toString(), event, id),
                )
            }
        } catch (error: Exception) {
            getSystemService(NotificationManager::class.java).notify(
                NOTIFICATION_ID,
                NotificationCompat.Builder(this, CHANNEL).setSmallIcon(android.R.drawable.ic_menu_mylocation)
                    .setContentTitle("Location sharing paused").setContentText(error.message?.take(120) ?: "Check permissions and connection.")
                    .setOngoing(false).build(),
            )
            stopSharing()
            stopSelf()
        }
    }

    private fun notification(): Notification = NotificationCompat.Builder(this, CHANNEL)
        .setSmallIcon(android.R.drawable.ic_menu_mylocation)
        .setContentTitle("HushGuard is sharing live location")
        .setContentText("Only selected verified contacts can access this active event share.")
        .setOngoing(true)
        .setOnlyAlertOnce(true)
        .setCategory(NotificationCompat.CATEGORY_SERVICE)
        .setContentIntent(PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), pendingFlags()))
        .addAction(0, "Stop sharing", PendingIntent.getService(this, 4104, Intent(this, LocationSharingService::class.java).setAction(ACTION_STOP), pendingFlags()))
        .build()

    private fun stopSharing() { updates?.cancel(); updates = null; ServiceCompat.stopForeground(this, ServiceCompat.STOP_FOREGROUND_REMOVE) }
    override fun onDestroy() { stopSharing(); scope.cancel(); super.onDestroy() }
    override fun onBind(intent: Intent?): IBinder? = null

    private fun pendingFlags() = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 23) PendingIntent.FLAG_IMMUTABLE else 0)

    companion object {
        private const val CHANNEL = "hushguard_live_location"
        private const val NOTIFICATION_ID = 4200
        private const val ACTION_STOP = "com.hushguard.android.action.STOP_LOCATION_SHARING"
        private const val EXTRA_SESSION_ID = "session_id"
        private const val EXTRA_EVENT_ID = "event_id"
        fun start(context: android.content.Context, sessionId: String, eventId: String) {
            val intent = Intent(context, LocationSharingService::class.java)
                .putExtra(EXTRA_SESSION_ID, sessionId).putExtra(EXTRA_EVENT_ID, eventId)
            ContextCompat.startForegroundService(context, intent)
        }
        fun stop(context: android.content.Context) {
            context.startService(Intent(context, LocationSharingService::class.java).setAction(ACTION_STOP))
        }
    }
}
