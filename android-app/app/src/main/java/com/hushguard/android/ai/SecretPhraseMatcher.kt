package com.hushguard.android.ai

import com.google.gson.JsonParser

/**
 * Stateful normalized matcher for on-device Secret SOS phrase recognition.
 * Prevents single-word matches, transient partial hallucinations, duplicate triggers,
 * and immediate re-triggers after activation or cancellation.
 * Never logs or exposes the configured phrase or transcripts.
 */
class SecretPhraseMatcher(
    private val requiredPartialConfirmations: Int = DEFAULT_PARTIAL_CONFIRMATIONS,
    private val cooldownMs: Long = DEFAULT_ACTIVATION_COOLDOWN_MS,
    private val postVerificationCooldownMs: Long = DEFAULT_POST_VERIFICATION_COOLDOWN_MS,
    private val clock: () -> Long = System::currentTimeMillis,
) {
    data class MatchDecision(
        val matched: Boolean,
        val source: String? = null,
        val reason: String = "no_match",
        val callbackType: String = "none",
        val attemptedMatch: Boolean = false,
        val suppressedByCooldown: Boolean = false,
        val phraseWordCount: Int = 0,
        val transcriptWordCount: Int = 0,
        val matchedWordOverlap: Int = 0,
    )

    private var phraseWords: List<String> = emptyList()
    private var consecutivePartialHits: Int = 0
    private var utteranceTriggered: Boolean = false
    private var cooldownUntilMs: Long = 0L
    private var verificationInProgress: Boolean = false

    @Synchronized
    fun updatePhrase(normalizedPhrase: String?) {
        val words = normalizedPhrase
            ?.let { SecretPhrasePolicy.validate(it) }
            ?.takeIf { it.isValid }
            ?.words
            ?: emptyList()
        phraseWords = words
        consecutivePartialHits = 0
        utteranceTriggered = false
    }

    @Synchronized
    fun isConfigured(): Boolean = phraseWords.size in SecretPhrasePolicy.MIN_WORDS..SecretPhrasePolicy.MAX_WORDS

    @Synchronized
    fun setVerificationInProgress(active: Boolean) {
        verificationInProgress = active
        consecutivePartialHits = 0
        if (!active) {
            utteranceTriggered = false
            cooldownUntilMs = maxOf(cooldownUntilMs, clock() + postVerificationCooldownMs)
        }
    }

    @Synchronized
    fun resetUtterance() {
        consecutivePartialHits = 0
        utteranceTriggered = false
    }

    @Synchronized
    internal fun clearCooldownForTest() {
        consecutivePartialHits = 0
        utteranceTriggered = false
        verificationInProgress = false
        cooldownUntilMs = 0L
    }

    @Synchronized
    fun onPartialJson(voskJson: String): MatchDecision =
        onPartialTranscript(extractField(voskJson, "partial"))

    @Synchronized
    fun onFinalJson(voskJson: String): MatchDecision =
        onFinalTranscript(extractField(voskJson, "text"))

    @Synchronized
    fun onPartialTranscript(transcript: String): MatchDecision {
        val words = SecretPhrasePolicy.normalizeWords(transcript)
        val hasWords = words.isNotEmpty()
        val pCount = phraseWords.size
        val tCount = words.size
        val overlap = if (hasWords && pCount > 0) phraseWords.count { it in words } else 0
        if (phraseWords.isEmpty()) {
            return MatchDecision(matched = false, reason = "disabled", callbackType = "partial", attemptedMatch = false, phraseWordCount = pCount, transcriptWordCount = tCount)
        }
        if (verificationInProgress) {
            consecutivePartialHits = 0
            return MatchDecision(
                matched = false,
                reason = "verification_active",
                callbackType = "partial",
                attemptedMatch = hasWords,
                suppressedByCooldown = hasWords,
                phraseWordCount = pCount,
                transcriptWordCount = tCount,
                matchedWordOverlap = overlap,
            )
        }
        if (clock() < cooldownUntilMs) {
            consecutivePartialHits = 0
            return MatchDecision(
                matched = false,
                reason = "cooldown",
                callbackType = "partial",
                attemptedMatch = hasWords,
                suppressedByCooldown = hasWords,
                phraseWordCount = pCount,
                transcriptWordCount = tCount,
                matchedWordOverlap = overlap,
            )
        }
        if (utteranceTriggered) {
            return MatchDecision(
                matched = false,
                reason = "duplicate_suppressed",
                callbackType = "partial",
                attemptedMatch = hasWords,
                suppressedByCooldown = hasWords,
                phraseWordCount = pCount,
                transcriptWordCount = tCount,
                matchedWordOverlap = overlap,
            )
        }
        if (!hasWords) {
            consecutivePartialHits = 0
            return MatchDecision(matched = false, reason = "empty_transcript", callbackType = "partial", attemptedMatch = false, phraseWordCount = pCount, transcriptWordCount = 0)
        }

        if (containsExactContiguousPhrase(words, phraseWords)) {
            consecutivePartialHits += 1
            if (consecutivePartialHits >= requiredPartialConfirmations) {
                utteranceTriggered = true
                cooldownUntilMs = clock() + cooldownMs
                return MatchDecision(
                    matched = true,
                    source = "partial",
                    reason = "confirmed_partial",
                    callbackType = "partial",
                    attemptedMatch = true,
                    phraseWordCount = pCount,
                    transcriptWordCount = tCount,
                    matchedWordOverlap = overlap,
                )
            }
            return MatchDecision(
                matched = false,
                reason = "awaiting_partial_confirmation",
                callbackType = "partial",
                attemptedMatch = true,
                phraseWordCount = pCount,
                transcriptWordCount = tCount,
                matchedWordOverlap = overlap,
            )
        }

        consecutivePartialHits = 0
        return MatchDecision(
            matched = false,
            reason = "no_match",
            callbackType = "partial",
            attemptedMatch = true,
            phraseWordCount = pCount,
            transcriptWordCount = tCount,
            matchedWordOverlap = overlap,
        )
    }

    @Synchronized
    fun onFinalTranscript(transcript: String): MatchDecision {
        val alreadyTriggered = utteranceTriggered
        consecutivePartialHits = 0
        utteranceTriggered = false

        val words = SecretPhrasePolicy.normalizeWords(transcript)
        val hasWords = words.isNotEmpty()
        val pCount = phraseWords.size
        val tCount = words.size
        val overlap = if (hasWords && pCount > 0) phraseWords.count { it in words } else 0
        if (phraseWords.isEmpty()) {
            return MatchDecision(matched = false, reason = "disabled", callbackType = "final", attemptedMatch = false, phraseWordCount = pCount, transcriptWordCount = tCount)
        }
        if (verificationInProgress) {
            return MatchDecision(
                matched = false,
                reason = "verification_active",
                callbackType = "final",
                attemptedMatch = hasWords,
                suppressedByCooldown = hasWords,
                phraseWordCount = pCount,
                transcriptWordCount = tCount,
                matchedWordOverlap = overlap,
            )
        }
        if (alreadyTriggered) {
            return MatchDecision(
                matched = false,
                reason = "duplicate_suppressed",
                callbackType = "final",
                attemptedMatch = hasWords,
                suppressedByCooldown = hasWords,
                phraseWordCount = pCount,
                transcriptWordCount = tCount,
                matchedWordOverlap = overlap,
            )
        }
        if (clock() < cooldownUntilMs) {
            return MatchDecision(
                matched = false,
                reason = "cooldown",
                callbackType = "final",
                attemptedMatch = hasWords,
                suppressedByCooldown = hasWords,
                phraseWordCount = pCount,
                transcriptWordCount = tCount,
                matchedWordOverlap = overlap,
            )
        }
        if (!hasWords) {
            return MatchDecision(matched = false, reason = "empty_transcript", callbackType = "final", attemptedMatch = false, phraseWordCount = pCount, transcriptWordCount = 0)
        }

        if (containsExactContiguousPhrase(words, phraseWords)) {
            cooldownUntilMs = clock() + cooldownMs
            return MatchDecision(
                matched = true,
                source = "final",
                reason = "exact_final",
                callbackType = "final",
                attemptedMatch = true,
                phraseWordCount = pCount,
                transcriptWordCount = tCount,
                matchedWordOverlap = overlap,
            )
        }
        return MatchDecision(
            matched = false,
            reason = "no_match",
            callbackType = "final",
            attemptedMatch = true,
            phraseWordCount = pCount,
            transcriptWordCount = tCount,
            matchedWordOverlap = overlap,
        )
    }

    companion object {
        const val DEFAULT_PARTIAL_CONFIRMATIONS = 2
        const val DEFAULT_ACTIVATION_COOLDOWN_MS = 25_000L
        const val DEFAULT_POST_VERIFICATION_COOLDOWN_MS = 10_000L

        internal fun containsExactContiguousPhrase(
            transcriptWords: List<String>,
            phraseWords: List<String>,
        ): Boolean {
            if (phraseWords.size < SecretPhrasePolicy.MIN_WORDS || transcriptWords.size < phraseWords.size) {
                return false
            }
            val lastStart = transcriptWords.size - phraseWords.size
            for (start in 0..lastStart) {
                var allEqual = true
                for (offset in phraseWords.indices) {
                    if (transcriptWords[start + offset] != phraseWords[offset]) {
                        allEqual = false
                        break
                    }
                }
                if (allEqual) return true
            }
            return false
        }

        internal fun extractField(voskJson: String, field: String): String {
            if (voskJson.isBlank()) return ""
            return runCatching {
                val obj = JsonParser.parseString(voskJson).asJsonObject
                obj.get(field)?.takeIf { !it.isJsonNull }?.asString.orEmpty()
            }.getOrDefault("")
        }
    }
}
