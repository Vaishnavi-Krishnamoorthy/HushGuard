package com.hushguard.android.service

import android.util.Log
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Intent
import android.os.Build
import androidx.core.app.NotificationCompat
import com.google.firebase.FirebaseApp
import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import com.hushguard.android.HushGuardApplication
import com.hushguard.android.MainActivity
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import java.util.UUID

class HushGuardFirebaseMessagingService : FirebaseMessagingService() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onNewToken(token: String) {
        super.onNewToken(token)
        if (FirebaseApp.getApps(this).isEmpty()) return
        val graph = (application as HushGuardApplication).graph
        scope.launch {
            if (graph.repository.isAuthenticated()) {
                val deviceId = graph.secureStore.get(DEVICE_ID_KEY) ?: UUID.randomUUID().toString().also { graph.secureStore.put(DEVICE_ID_KEY, it) }
                runCatching { graph.repository.registerPushToken(token, deviceId) }
                    .onFailure { Log.w(TAG, "Push token registration failed; it will be retried when the app opens.") }
            }
        }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        super.onMessageReceived(message)
        // Display a neutral update; backend delivery status remains authoritative in the app.
        val manager = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            manager.createNotificationChannel(NotificationChannel(PUSH_CHANNEL, "HushGuard updates", NotificationManager.IMPORTANCE_DEFAULT))
        }
        val content = message.notification?.body ?: "Open HushGuard to review the latest account update."
        val notification = NotificationCompat.Builder(this, PUSH_CHANNEL)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle("HushGuard update")
            .setContentText(content.take(160))
            .setAutoCancel(true)
            .setContentIntent(PendingIntent.getActivity(this, 4103, Intent(this, MainActivity::class.java), PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 23) PendingIntent.FLAG_IMMUTABLE else 0)))
            .build()
        manager.notify((System.currentTimeMillis() % Int.MAX_VALUE).toInt(), notification)
        Log.i(TAG, "Received a HushGuard push event with ${message.data.size} fields.")
    }

    companion object {
        private const val TAG = "HushGuardPush"
        private const val PUSH_CHANNEL = "hushguard_updates"
        private const val DEVICE_ID_KEY = "push_device_id"
    }
}
