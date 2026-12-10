package com.hushguard.android.ui

import com.google.i18n.phonenumbers.PhoneNumberUtil
import com.google.i18n.phonenumbers.Phonenumber
import java.util.Locale

data class PhoneCountry(val regionCode: String, val name: String, val callingCode: String)

data class PhoneNumberInput(val country: PhoneCountry, val nationalNumber: String)

data class PhoneNumberValidation(val e164: String? = null, val error: String? = null)

object PhoneNumberFormatter {
    private val phoneUtil = PhoneNumberUtil.getInstance()

    val countries: List<PhoneCountry> = phoneUtil.supportedRegions
        .filter { it.length == 2 }
        .map { region ->
            PhoneCountry(
                regionCode = region,
                name = Locale.Builder().setRegion(region).build().getDisplayCountry(Locale.getDefault()).ifBlank { region },
                callingCode = "+${phoneUtil.getCountryCodeForRegion(region)}",
            )
        }
        .distinctBy(PhoneCountry::regionCode)
        .sortedWith(compareBy<PhoneCountry> { it.regionCode != "IN" }.thenBy { it.name })

    val defaultCountry: PhoneCountry get() = countries.first { it.regionCode == "IN" }

    fun normalize(country: PhoneCountry, input: String): PhoneNumberValidation {
        val value = input.trim()
        if (value.isEmpty()) return PhoneNumberValidation()
        if (value.any { it !in '0'..'9' && it !in " +().-" }) {
            return PhoneNumberValidation(error = "Use digits only; spaces, +, parentheses, and hyphens are okay.")
        }

        val explicitInternational = value.startsWith("+") || value.startsWith("00")
        val normalizedInput = if (value.startsWith("00")) "+${value.drop(2)}" else value
        val digits = value.filter { it in '0'..'9' }
        val parsed = when {
            explicitInternational -> parse(normalizedInput, country.regionCode)
            digits.startsWith(phoneUtil.getCountryCodeForRegion(country.regionCode).toString()) -> {
                val alreadyPrefixed = parse("+$digits", country.regionCode)
                if (alreadyPrefixed != null && phoneUtil.isValidNumber(alreadyPrefixed)) alreadyPrefixed
                else parse(value, country.regionCode)
            }
            else -> parse(value, country.regionCode)
        } ?: return PhoneNumberValidation(error = validationMessage(country))

        if (!phoneUtil.isValidNumber(parsed)) return PhoneNumberValidation(error = validationMessage(country))
        val selectedCallingCode = phoneUtil.getCountryCodeForRegion(country.regionCode)
        if (value.startsWith("+") && parsed.countryCode != selectedCallingCode) {
            return PhoneNumberValidation(error = "The number does not match the selected country code (${country.callingCode}).")
        }
        if (country.regionCode == "IN") {
            val nationalNumber = parsed.nationalNumber.toString()
            if (nationalNumber.length != 10 || nationalNumber.firstOrNull() !in '6'..'9') {
                return PhoneNumberValidation(error = "Enter a 10-digit Indian mobile number starting with 6, 7, 8, or 9.")
            }
        }

        return PhoneNumberValidation(e164 = phoneUtil.format(parsed, PhoneNumberUtil.PhoneNumberFormat.E164))
    }

    fun fromE164(value: String?): PhoneNumberInput {
        val normalized = value.orEmpty().trim()
        val parsed = parse(normalized, null)
        val regionCode = parsed?.let(phoneUtil::getRegionCodeForNumber)
            ?.takeIf { region -> countries.any { it.regionCode == region } }
        val country = regionCode?.let { code -> countries.first { it.regionCode == code } }
            ?: defaultCountry
        val nationalNumber = parsed?.nationalNumber?.toString().orEmpty()
        return PhoneNumberInput(country, nationalNumber)
    }

    private fun parse(value: String, regionCode: String?): Phonenumber.PhoneNumber? =
        runCatching { phoneUtil.parse(value, regionCode) }.getOrNull()

    private fun validationMessage(country: PhoneCountry): String =
        if (country.regionCode == "IN") {
            "Enter a 10-digit Indian mobile number starting with 6, 7, 8, or 9."
        } else {
            "Enter a valid phone number for ${country.name}, including its national area code if needed."
        }
}
