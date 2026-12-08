package com.hushguard.android.data

import com.hushguard.android.data.repository.shouldClearAccountCache
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AccountCachePolicyTest {
    @Test
    fun cachedEmergencyAndContactDataIsClearedOnlyWhenAccountIdentityChanges() {
        assertFalse(shouldClearAccountCache(null, "user-a"))
        assertFalse(shouldClearAccountCache("user-a", "user-a"))
        assertTrue(shouldClearAccountCache("user-a", "user-b"))
    }
}
