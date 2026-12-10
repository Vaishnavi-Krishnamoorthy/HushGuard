package com.hushguard.android.ui

import java.net.URI
import java.net.URLDecoder
import java.nio.charset.StandardCharsets

object EmailVerificationLink {
    private val tokenPattern = Regex("^[A-Za-z0-9_-]{32,256}$")

    fun tokenFrom(uriValue: String?): String? {
        if (uriValue.isNullOrBlank()) return null
        val uri = runCatching { URI(uriValue) }.getOrNull() ?: return null
        if (
            uri.scheme?.equals("hushguard", ignoreCase = true) != true ||
            uri.host?.equals("verify-email", ignoreCase = true) != true ||
            !uri.rawPath.isNullOrEmpty()
        ) return null

        val token = uri.rawQuery.orEmpty()
            .split('&')
            .mapNotNull { parameter ->
                val parts = parameter.split('=', limit = 2)
                if (parts.size != 2) return@mapNotNull null
                val charset = StandardCharsets.UTF_8.name()
                val key = runCatching { URLDecoder.decode(parts[0], charset) }.getOrNull()
                if (key == "token") runCatching { URLDecoder.decode(parts[1], charset) }.getOrNull() else null
            }
            .firstOrNull()
            ?.trim()
            ?: return null

        return token.takeIf(tokenPattern::matches)
    }
}
