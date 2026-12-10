package com.hushguard.android.ai

/** Validates and normalizes user-configured Secret SOS phrases (2-4 distinctive words). */
object SecretPhrasePolicy {
    const val MIN_WORDS = 2
    const val MAX_WORDS = 4

    data class ValidationResult(
        val isValid: Boolean,
        val normalizedPhrase: String? = null,
        val words: List<String> = emptyList(),
        val error: String? = null,
    )

    fun validate(rawInput: String): ValidationResult {
        val rawTokens = rawInput.trim().split(WHITESPACE_REGEX).filter { it.isNotEmpty() }
        if (rawTokens.isEmpty()) {
            return ValidationResult(isValid = false, error = "Enter a secret phrase with 2 to 4 distinctive words.")
        }
        if (rawTokens.size !in MIN_WORDS..MAX_WORDS) {
            return ValidationResult(isValid = false, error = "Use between 2 and 4 words for your secret phrase.")
        }
        if (rawTokens.any { !WORD_REGEX.matches(it) }) {
            return ValidationResult(
                isValid = false,
                error = "Use spoken English words with letters only (no numbers or punctuation).",
            )
        }
        val words = rawTokens.map { it.lowercase() }
        if (words.any { it.length < 2 }) {
            return ValidationResult(isValid = false, error = "Each word must be at least 2 letters long.")
        }
        if (words.distinct().size != words.size) {
            return ValidationResult(isValid = false, error = "Use distinct words without repeating the same word.")
        }
        val distinctiveCount = words.count { it.length >= 3 && it !in COMMON_CONVERSATIONAL_WORDS }
        if (distinctiveCount < 2) {
            return ValidationResult(
                isValid = false,
                error = "Choose at least 2 distinctive words and avoid common everyday phrases.",
            )
        }
        return ValidationResult(
            isValid = true,
            normalizedPhrase = words.joinToString(" "),
            words = words,
        )
    }

    fun normalizeWords(transcript: String): List<String> =
        transcript
            .lowercase()
            .replace(NON_LETTER_REGEX, " ")
            .trim()
            .split(WHITESPACE_REGEX)
            .filter { it.isNotEmpty() }

    private val WHITESPACE_REGEX = Regex("\\s+")
    private val WORD_REGEX = Regex("^[A-Za-z]+$")
    private val NON_LETTER_REGEX = Regex("[^a-z]+")

    private val COMMON_CONVERSATIONAL_WORDS = setOf(
        "the", "and", "for", "are", "but", "not", "you", "all", "can", "had", "her", "was", "one",
        "our", "out", "has", "his", "how", "man", "new", "now", "old", "see", "two", "way", "who",
        "did", "get", "let", "put", "say", "she", "too", "use", "yes", "hey", "bye", "okay", "ok",
        "hi", "hello", "there", "here", "this", "that", "with", "from", "they", "will", "have",
        "what", "when", "where", "why", "which", "their", "them", "then", "than", "been", "being",
        "were", "your", "yours", "mine", "more", "some", "such", "very", "just", "only", "also",
        "well", "good", "fine", "nice", "sure", "yeah", "nope", "please", "thanks", "thank",
        "sorry", "help", "call", "stop", "wait", "look", "come", "go", "going", "want", "need",
        "know", "think", "like", "make", "time", "today", "tomorrow", "morning", "night",
    )
}
