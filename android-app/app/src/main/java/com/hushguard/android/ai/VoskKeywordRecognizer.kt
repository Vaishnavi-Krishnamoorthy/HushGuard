package com.hushguard.android.ai

import android.content.Context
import android.content.res.AssetManager
import org.vosk.LibVosk
import org.vosk.Model
import org.vosk.Recognizer
import java.io.File
import kotlin.math.abs
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

interface KeywordRecognizer : AutoCloseable {
    fun processPcm16(samples: ShortArray, length: Int, matcher: SecretPhraseMatcher): SecretPhraseMatcher.MatchDecision
    fun reset()
}

/** Gently boosts quiet speech chunks for Vosk without amplifying room silence or altering the acoustic detector stream. */
internal object KeywordAudioNormalizer {
    private const val NOISE_FLOOR_RMS = 0.003
    private const val TARGET_RMS = 0.08
    private const val MAX_GAIN = 6.0
    private const val PEAK_CEILING = 0.85 * 32767.0

    fun normalizeForSpeech(samples: ShortArray, length: Int): ShortArray {
        val bounded = minOf(length, samples.size)
        if (bounded <= 0) return ShortArray(0)
        var sumSq = 0.0
        var maxAbs = 0
        for (i in 0 until bounded) {
            val s = samples[i].toInt()
            val a = abs(s)
            if (a > maxAbs) maxAbs = a
            sumSq += s.toDouble() * s
        }
        val rms = sqrt(sumSq / bounded) / 32768.0
        if (rms < NOISE_FLOOR_RMS || rms >= TARGET_RMS || maxAbs == 0) {
            return if (bounded == samples.size) samples else samples.copyOf(bounded)
        }
        val desiredGain = min(TARGET_RMS / rms, MAX_GAIN)
        val peakSafeGain = PEAK_CEILING / maxAbs.toDouble()
        val gain = min(desiredGain, peakSafeGain)
        if (gain <= 1.05) {
            return if (bounded == samples.size) samples else samples.copyOf(bounded)
        }
        return ShortArray(bounded) { index ->
            (samples[index] * gain).roundToInt().coerceIn(Short.MIN_VALUE.toInt(), Short.MAX_VALUE.toInt()).toShort()
        }
    }
}

/**
 * On-device offline speech recognizer backed by Vosk and vosk-model-small-en-us-0.15.
 * Never prints transcripts or configured phrases to logs.
 */
class VoskKeywordRecognizer(context: Context) : KeywordRecognizer {
    private val model: Model
    private val recognizer: Recognizer

    init {
        LibVosk.vosk_set_log_level(-1)
        val modelDir = ensureModelUnpacked(context.applicationContext)
        model = Model(modelDir.absolutePath)
        recognizer = Recognizer(model, AudioFeatureExtractor.SAMPLE_RATE.toFloat()).apply {
            setWords(false)
            setPartialWords(false)
        }
    }

    override fun processPcm16(
        samples: ShortArray,
        length: Int,
        matcher: SecretPhraseMatcher,
    ): SecretPhraseMatcher.MatchDecision {
        if (length <= 0) return SecretPhraseMatcher.MatchDecision(matched = false, reason = "empty_audio")
        val normalized = KeywordAudioNormalizer.normalizeForSpeech(samples, length)
        val isUtteranceEnd = recognizer.acceptWaveForm(normalized, normalized.size)
        val decision = if (isUtteranceEnd) {
            matcher.onFinalJson(recognizer.result)
        } else {
            matcher.onPartialJson(recognizer.partialResult)
        }
        if (decision.matched) {
            recognizer.reset()
        }
        return decision
    }

    override fun reset() {
        recognizer.reset()
    }

    override fun close() {
        runCatching { recognizer.close() }
        runCatching { model.close() }
    }

    companion object {
        const val MODEL_NAME = "vosk-model-small-en-us-0.15"
        const val MODEL_VERSION = "vosk-en-us-small-0.15"
        private const val MODEL_MARKER_VERSION = "0.15-30f26242"

        internal fun ensureModelUnpacked(context: Context): File {
            val targetDir = File(context.filesDir, "models/$MODEL_NAME")
            val marker = File(targetDir, ".hushguard_ready")
            val requiredFinalMdl = File(targetDir, "am/final.mdl")
            val requiredGraph = File(targetDir, "graph/Gr.fst")
            if (marker.exists() &&
                marker.readText().trim() == MODEL_MARKER_VERSION &&
                requiredFinalMdl.exists() &&
                requiredGraph.exists()
            ) {
                return targetDir
            }
            targetDir.deleteRecursively()
            targetDir.mkdirs()
            copyAssetDir(context.assets, MODEL_NAME, targetDir)
            require(requiredFinalMdl.exists() && requiredGraph.exists()) {
                "Bundled offline Vosk speech model is missing or incomplete."
            }
            marker.writeText(MODEL_MARKER_VERSION)
            return targetDir
        }

        private fun copyAssetDir(assets: AssetManager, assetPath: String, destDir: File) {
            val children = assets.list(assetPath).orEmpty()
            if (children.isEmpty()) {
                destDir.parentFile?.mkdirs()
                assets.open(assetPath).buffered(ASSET_COPY_BUFFER_BYTES).use { input ->
                    destDir.outputStream().buffered(ASSET_COPY_BUFFER_BYTES).use { output ->
                        input.copyTo(output, ASSET_COPY_BUFFER_BYTES)
                    }
                }
                return
            }
            destDir.mkdirs()
            for (child in children) {
                if (child == ".ready") continue
                copyAssetDir(assets, "$assetPath/$child", File(destDir, child))
            }
        }

        private const val ASSET_COPY_BUFFER_BYTES = 64 * 1024
    }
}
