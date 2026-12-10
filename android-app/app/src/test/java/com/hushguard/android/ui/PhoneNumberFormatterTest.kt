package com.hushguard.android.ui

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PhoneNumberFormatterTest {
    private fun country(region: String) = PhoneNumberFormatter.countries.first { it.regionCode == region }

    @Test
    fun defaultsToIndiaAndNormalizesIndianMobileNumbers() {
        assertEquals("IN", PhoneNumberFormatter.defaultCountry.regionCode)
        assertEquals("+919876543210", PhoneNumberFormatter.normalize(country("IN"), "98765 43210").e164)
        assertEquals("+919876543210", PhoneNumberFormatter.normalize(country("IN"), "+91 98765-43210").e164)
        assertEquals("+919876543210", PhoneNumberFormatter.normalize(country("IN"), "919876543210").e164)
    }

    @Test
    fun rejectsInvalidIndianMobileNumbers() {
        assertTrue(PhoneNumberFormatter.normalize(country("IN"), "1234567890").error.orEmpty().contains("10-digit Indian"))
        assertTrue(PhoneNumberFormatter.normalize(country("IN"), "987654321").error.orEmpty().contains("10-digit Indian"))
    }

    @Test
    fun normalizesUkNationalAndInternationalPrefixes() {
        assertEquals("+447911123456", PhoneNumberFormatter.normalize(country("GB"), "07911 123456").e164)
        assertEquals("+447911123456", PhoneNumberFormatter.normalize(country("GB"), "0044 7911 123456").e164)
        assertEquals("+447911123456", PhoneNumberFormatter.normalize(country("GB"), "447911123456").e164)
    }

    @Test
    fun normalizesAustralianNationalAndInternationalPrefixes() {
        assertEquals("+61412345678", PhoneNumberFormatter.normalize(country("AU"), "0412 345 678").e164)
        assertEquals("+61412345678", PhoneNumberFormatter.normalize(country("AU"), "+61 412 345 678").e164)
        assertEquals("+61412345678", PhoneNumberFormatter.normalize(country("AU"), "0061 412 345 678").e164)
    }

    @Test
    fun validatesOtherCountriesAndRejectsInvalidInternationalNumbers() {
        assertEquals("+6591234567", PhoneNumberFormatter.normalize(country("SG"), "9123 4567").e164)
        assertEquals("+14152345678", PhoneNumberFormatter.normalize(country("US"), "415 234 5678").e164)
        assertEquals("+447911123456", PhoneNumberFormatter.normalize(country("US"), "011 44 7911 123456").e164)
        assertNull(PhoneNumberFormatter.normalize(country("GB"), "07123").e164)
        assertTrue(PhoneNumberFormatter.normalize(country("IN"), "+1 415 234 5678").error.orEmpty().contains("does not match"))
    }

    @Test
    fun countrySelectorIncludesRegionsWithSharedCallingCodesAndSplitsStoredNumber() {
        assertEquals(country("US").callingCode, country("CA").callingCode)
        val input = PhoneNumberFormatter.fromE164("+447911123456")
        assertEquals("+44", input.country.callingCode)
        assertEquals("7911123456", input.nationalNumber)
        assertNotNull(PhoneNumberFormatter.countries.firstOrNull { it.regionCode == "AU" })
    }
}
