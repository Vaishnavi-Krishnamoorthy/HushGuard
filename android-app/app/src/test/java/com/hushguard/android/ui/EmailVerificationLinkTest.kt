package com.hushguard.android.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class EmailVerificationLinkTest {
    private val token = "A_abcdefghijklmnopqrstuvwxyz0123456789"

    @Test
    fun extractsTokenFromVerificationAppLink() {
        assertEquals(token, EmailVerificationLink.tokenFrom("hushguard://verify-email?token=$token"))
    }

    @Test
    fun decodesUrlEncodedTokenAndIgnoresOtherQueryParameters() {
        val encodedToken = "%41${token.drop(1)}"
        assertEquals(token, EmailVerificationLink.tokenFrom("hushguard://verify-email?source=email&token=$encodedToken"))
    }

    @Test
    fun rejectsUnexpectedSchemeHostOrInvalidToken() {
        assertNull(EmailVerificationLink.tokenFrom("https://example.test/verify-email?token=$token"))
        assertNull(EmailVerificationLink.tokenFrom("hushguard://profile?token=$token"))
        assertNull(EmailVerificationLink.tokenFrom("hushguard://verify-email/unexpected?token=$token"))
        assertNull(EmailVerificationLink.tokenFrom("relative/path?token=$token"))
        assertNull(EmailVerificationLink.tokenFrom("hushguard://verify-email?token=short"))
    }
}
