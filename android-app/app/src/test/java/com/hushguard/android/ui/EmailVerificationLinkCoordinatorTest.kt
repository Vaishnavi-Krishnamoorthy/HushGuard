package com.hushguard.android.ui

import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import org.junit.Assert.assertEquals
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class EmailVerificationLinkCoordinatorTest {
    private val token = "A_abcdefghijklmnopqrstuvwxyz0123456789"

    @Test
    fun coldStartWaitsForBootstrapBeforeVerifying() = runTest {
        val state = MutableStateFlow(HushGuardUiState(route = "splash"))
        val verified = mutableListOf<String>()
        val coordinator = EmailVerificationLinkCoordinator(state) { verified += it }

        val job = launch { coordinator.handle(token) }
        runCurrent()
        assertEquals(emptyList<String>(), verified)

        state.value = HushGuardUiState(route = "onboarding")
        runCurrent()
        assertEquals(listOf(token), verified)
        job.join()
    }

    @Test
    fun alreadyOpenAppVerifiesImmediately() = runTest {
        val state = MutableStateFlow(HushGuardUiState(route = "home"))
        val verified = mutableListOf<String>()
        val coordinator = EmailVerificationLinkCoordinator(state) { verified += it }

        coordinator.handle(token)

        assertEquals(listOf(token), verified)
    }

    @Test
    fun waitsForBusyAppAndSubmitsDuplicateLinkOnlyOnce() = runTest {
        val state = MutableStateFlow(HushGuardUiState(route = "home", busy = true))
        var calls = 0
        val coordinator = EmailVerificationLinkCoordinator(state) { calls += 1 }

        val first = launch { coordinator.handle(token) }
        val duplicate = launch { coordinator.handle(token) }
        runCurrent()
        assertEquals(0, calls)

        state.value = state.value.copy(busy = false)
        runCurrent()
        assertEquals(1, calls)
        first.join()
        duplicate.join()
    }
}
