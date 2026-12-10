package com.hushguard.android.ai

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class SecretPhrasePolicyAndMatcherTest {

    @Test
    fun phrasePolicyRequiresTwoToFourDistinctiveWords() {
        assertTrue(SecretPhrasePolicy.validate("blue falcon").isValid)
        assertTrue(SecretPhrasePolicy.validate("  Amber   Lotus  River ").isValid)
        assertEquals("amber lotus river", SecretPhrasePolicy.validate("  Amber   Lotus  River ").normalizedPhrase)
        assertTrue(SecretPhrasePolicy.validate("quiet silver pine crest").isValid)

        assertFalse(SecretPhrasePolicy.validate("").isValid)
        assertFalse(SecretPhrasePolicy.validate("falcon").isValid)
        assertFalse(SecretPhrasePolicy.validate("one two three four five").isValid)
        assertFalse(SecretPhrasePolicy.validate("falcon falcon").isValid)
        assertFalse(SecretPhrasePolicy.validate("blue 911").isValid)
        assertFalse(SecretPhrasePolicy.validate("blue-falcon").isValid)
        assertFalse(SecretPhrasePolicy.validate("hello there").isValid)
        assertFalse(SecretPhrasePolicy.validate("help me").isValid)
        assertFalse(SecretPhrasePolicy.validate("thank you please").isValid)
    }

    @Test
    fun exactNormalizedPhraseRecognitionTriggersOnFinalAndConfirmedPartial() {
        var now = 1_000L
        val matcher = SecretPhraseMatcher(
            requiredPartialConfirmations = 2,
            cooldownMs = 25_000L,
            postVerificationCooldownMs = 10_000L,
            clock = { now },
        )
        matcher.updatePhrase("blue falcon river")

        val finalMatch = matcher.onFinalJson("""{"text": "Blue, Falcon River!"}""")
        assertTrue(finalMatch.matched)
        assertEquals("final", finalMatch.source)

        now += 30_000L
        val partial1 = matcher.onPartialJson("""{"partial": "okay blue falcon river"}""")
        assertFalse(partial1.matched)
        val partial2 = matcher.onPartialJson("""{"partial": "okay blue falcon river"}""")
        assertTrue(partial2.matched)
        assertEquals("partial", partial2.source)

        // Trailing final result for the same utterance must not trigger a duplicate.
        val trailingFinal = matcher.onFinalJson("""{"text": "okay blue falcon river"}""")
        assertFalse(trailingFinal.matched)
        assertEquals("duplicate_suppressed", trailingFinal.reason)
    }

    @Test
    fun incorrectPhraseIsRejected() {
        val matcher = SecretPhraseMatcher()
        matcher.updatePhrase("blue falcon river")

        assertFalse(matcher.onFinalJson("""{"text": "red falcon river"}""").matched)
        assertFalse(matcher.onFinalJson("""{"text": "river falcon blue"}""").matched)
        assertFalse(matcher.onFinalJson("""{"text": "blue sky falcon river"}""").matched)
        assertFalse(matcher.onFinalJson("""{"text": "blueberry falcon river"}""").matched)
    }

    @Test
    fun partialPhraseAndSingleWordAreRejected() {
        val matcher = SecretPhraseMatcher()
        matcher.updatePhrase("blue falcon river")

        assertFalse(matcher.onPartialJson("""{"partial": "blue"}""").matched)
        assertFalse(matcher.onPartialJson("""{"partial": "blue"}""").matched)
        assertFalse(matcher.onFinalJson("""{"text": "blue"}""").matched)

        assertFalse(matcher.onPartialJson("""{"partial": "blue falcon"}""").matched)
        assertFalse(matcher.onPartialJson("""{"partial": "blue falcon"}""").matched)
        assertFalse(matcher.onFinalJson("""{"text": "blue falcon"}""").matched)

        assertFalse(matcher.onFinalJson("""{"text": "falcon river"}""").matched)
    }

    @Test
    fun transientSinglePartialHallucinationIsRejected() {
        val matcher = SecretPhraseMatcher(requiredPartialConfirmations = 2)
        matcher.updatePhrase("blue falcon")

        val transient = matcher.onPartialJson("""{"partial": "blue falcon"}""")
        assertFalse(transient.matched)
        val revised = matcher.onPartialJson("""{"partial": "blue fall on"}""")
        assertFalse(revised.matched)
        val finalResult = matcher.onFinalJson("""{"text": "blue fall on"}""")
        assertFalse(finalResult.matched)
    }

    @Test
    fun normalConversationIsRejected() {
        val matcher = SecretPhraseMatcher()
        matcher.updatePhrase("crimson lotus")

        val conversation = listOf(
            "good morning how are you doing today",
            "i am heading to the grocery store after work",
            "please pass the water bottle",
            "that movie was really funny",
            "let us meet near the station at five",
        )
        conversation.forEach { line ->
            assertFalse(matcher.onPartialTranscript(line).matched)
            assertFalse(matcher.onPartialTranscript(line).matched)
            assertFalse(matcher.onFinalTranscript(line).matched)
        }
    }

    @Test
    fun repeatedTriggersDuringVerificationAndCooldownArePrevented() {
        var now = 10_000L
        val matcher = SecretPhraseMatcher(
            requiredPartialConfirmations = 2,
            cooldownMs = 25_000L,
            postVerificationCooldownMs = 10_000L,
            clock = { now },
        )
        matcher.updatePhrase("amber falcon")

        assertTrue(matcher.onFinalTranscript("amber falcon").matched)

        // Immediate repeat within cooldown is suppressed.
        now += 2_000L
        assertFalse(matcher.onFinalTranscript("amber falcon").matched)

        // Even after cooldown elapses, an active verification window suppresses new triggers.
        matcher.setVerificationInProgress(true)
        now += 30_000L
        assertFalse(matcher.onFinalTranscript("amber falcon").matched)

        // After verification is cancelled ("I'm safe"), post-verification cooldown protects against immediate re-trigger.
        matcher.setVerificationInProgress(false)
        now += 5_000L
        assertFalse(matcher.onFinalTranscript("amber falcon").matched)

        // Once post-verification cooldown expires, detection resumes.
        now += 6_000L
        assertTrue(matcher.onFinalTranscript("amber falcon").matched)
    }
}
