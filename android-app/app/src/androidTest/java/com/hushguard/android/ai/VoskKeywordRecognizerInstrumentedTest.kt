package com.hushguard.android.ai

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.InputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder

class VoskKeywordRecognizerInstrumentedTest {

    @Test
    fun exactKeywordRecognizesWhileIncorrectPartialAndNormalSpeechAreRejected() {
        val appContext = ApplicationProvider.getApplicationContext<Context>()
        val testAssets = InstrumentationRegistry.getInstrumentation().context.assets

        VoskKeywordRecognizer(appContext).use { recognizer ->
            var now = 1_000L
            val matcher = SecretPhraseMatcher(
                requiredPartialConfirmations = 2,
                cooldownMs = 25_000L,
                postVerificationCooldownMs = 10_000L,
                clock = { now },
            )
            matcher.updatePhrase("blue falcon river")

            // 1. Incorrect phrase rejected
            assertFalse(feedWav(recognizer, matcher, testAssets.open("speech/incorrect_phrase.wav")))
            recognizer.reset()
            matcher.resetUtterance()

            // 2. Partial phrase rejected
            assertFalse(feedWav(recognizer, matcher, testAssets.open("speech/partial_phrase.wav")))
            recognizer.reset()
            matcher.resetUtterance()

            // 3. Normal conversation rejected
            assertFalse(feedWav(recognizer, matcher, testAssets.open("speech/normal_speech.wav")))
            recognizer.reset()
            matcher.resetUtterance()

            // 4. Exact keyword recognized
            assertTrue(feedWav(recognizer, matcher, testAssets.open("speech/exact_phrase.wav")))

            // 5. Repeated trigger immediately prevented by cooldown
            now += 2_000L
            assertFalse(feedWav(recognizer, matcher, testAssets.open("speech/exact_phrase.wav")))
        }
    }

    private fun feedWav(
        recognizer: VoskKeywordRecognizer,
        matcher: SecretPhraseMatcher,
        stream: InputStream,
    ): Boolean {
        val pcm = readWavPcm16Mono(stream) + ShortArray(24_000)
        val chunkSize = 4_000
        var offset = 0
        var matched = false
        while (offset < pcm.size) {
            val end = minOf(pcm.size, offset + chunkSize)
            val slice = pcm.copyOfRange(offset, end)
            if (recognizer.processPcm16(slice, slice.size, matcher).matched) {
                matched = true
            }
            offset = end
        }
        return matched
    }

    companion object {
        internal fun readWavPcm16Mono(stream: InputStream): ShortArray {
            val bytes = stream.use { it.readBytes() }
            require(bytes.size > 44) { "Invalid WAV fixture." }
            var cursor = 12
            var dataOffset = 44
            var dataSize = bytes.size - 44
            while (cursor + 8 <= bytes.size) {
                val id = String(bytes, cursor, 4, Charsets.US_ASCII)
                val size = ByteBuffer.wrap(bytes, cursor + 4, 4).order(ByteOrder.LITTLE_ENDIAN).int
                if (id == "data") {
                    dataOffset = cursor + 8
                    dataSize = minOf(size, bytes.size - dataOffset)
                    break
                }
                cursor += 8 + size + (size and 1)
            }
            val sampleCount = dataSize / 2
            val shorts = ShortArray(sampleCount)
            ByteBuffer.wrap(bytes, dataOffset, sampleCount * 2)
                .order(ByteOrder.LITTLE_ENDIAN)
                .asShortBuffer()
                .get(shorts)
            return shorts
        }
    }
}
