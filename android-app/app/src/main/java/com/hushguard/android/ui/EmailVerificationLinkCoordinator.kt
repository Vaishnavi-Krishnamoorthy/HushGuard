package com.hushguard.android.ui

import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.first

/** Waits for authentication bootstrap and de-duplicates links delivered to one app process. */
class EmailVerificationLinkCoordinator(
    private val state: StateFlow<HushGuardUiState>,
    private val verify: suspend (String) -> Unit,
) {
    private val submittedTokens = mutableSetOf<String>()

    suspend fun handle(token: String) {
        val cleanToken = token.trim()
        if (cleanToken.isEmpty() || !submittedTokens.add(cleanToken)) return

        try {
            state.first { current ->
                !current.busy && (current.route != "splash" || current.error != null)
            }
            verify(cleanToken)
        } catch (error: Throwable) {
            submittedTokens.remove(cleanToken)
            throw error
        }
    }
}
