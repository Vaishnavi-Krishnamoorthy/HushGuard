package com.hushguard.android

import android.os.Bundle
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import com.hushguard.android.ui.HushGuardApp
import com.hushguard.android.ui.EmailVerificationLink
import com.hushguard.android.ui.theme.HushGuardTheme

class MainActivity : ComponentActivity() {
    private var verificationLinkToken by mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        verificationLinkToken = EmailVerificationLink.tokenFrom(intent?.dataString)
        setContent {
            HushGuardTheme {
                HushGuardApp(
                    verificationLinkToken = verificationLinkToken,
                    onVerificationLinkHandled = { verificationLinkToken = null },
                )
            }
        }
    }

    override fun onNewIntent(intent: android.content.Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        verificationLinkToken = EmailVerificationLink.tokenFrom(intent.dataString)
    }
}
