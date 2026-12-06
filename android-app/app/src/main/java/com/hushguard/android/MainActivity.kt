package com.hushguard.android

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import com.hushguard.android.ui.HushGuardApp
import com.hushguard.android.ui.theme.HushGuardTheme

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { HushGuardTheme { HushGuardApp() } }
    }
}
