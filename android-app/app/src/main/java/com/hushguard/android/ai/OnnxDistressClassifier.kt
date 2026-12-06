package com.hushguard.android.ai

import android.content.Context
import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import java.io.File
import java.nio.FloatBuffer

data class WindowPrediction(
    val classification: String,
    val confidence: Float,
    val probabilities: Map<String, Float>,
    val features: AudioFeatureExtractor.InferenceFeatures,
    val timestamp: Long,
    val modelVersion: String = AudioFeatureExtractor.MODEL_VERSION,
)

/** Runs the repository's real hushguard_cnn.onnx artifact through ONNX Runtime Mobile. */
class OnnxDistressClassifier(context: Context) : AutoCloseable {
    private val environment = OrtEnvironment.getEnvironment()
    private val options = OrtSession.SessionOptions().apply { setIntraOpNumThreads(2) }
    private val session: OrtSession

    init {
        val modelFile = File(context.filesDir, "models/hushguard_cnn.onnx")
        if (!modelFile.exists() || modelFile.length() < 1_000_000) {
            modelFile.parentFile?.mkdirs()
            context.assets.open("hushguard_cnn.onnx").use { input -> modelFile.outputStream().use(input::copyTo) }
        }
        require(modelFile.exists() && modelFile.length() > 1_000_000) { "Bundled acoustic model is missing or truncated." }
        session = environment.createSession(modelFile.absolutePath, options)
        require(session.inputNames.containsAll(setOf("mel_spec", "mfcc"))) { "ONNX model input names do not match the AI contract." }
        require(session.outputNames.contains("logits")) { "ONNX model output 'logits' is missing." }
    }

    fun predict(waveform16k: FloatArray): WindowPrediction {
        val extracted = AudioFeatureExtractor.extract(waveform16k)
        val mel = OnnxTensor.createTensor(environment, FloatBuffer.wrap(extracted.mel), longArrayOf(1, 1, 64, 126))
        val mfcc = OnnxTensor.createTensor(environment, FloatBuffer.wrap(extracted.mfcc), longArrayOf(1, 3, 40, 126))
        val probabilities = try {
            session.run(mapOf("mel_spec" to mel, "mfcc" to mfcc)).use { result ->
                val logits = ((result.get("logits").orElseThrow().value as Array<*>)[0] as FloatArray)
                softmax(logits)
            }
        } finally {
            mel.close()
            mfcc.close()
        }
        require(probabilities.size == LABELS.size) { "Model returned ${probabilities.size} classes; expected ${LABELS.size}." }
        val winner = probabilities.indices.maxBy { probabilities[it] }
        return WindowPrediction(LABELS[winner], probabilities[winner], LABELS.zip(probabilities.toList()).toMap(), extracted, System.currentTimeMillis())
    }

    override fun close() {
        session.close()
        options.close()
    }

    private fun softmax(logits: FloatArray): FloatArray {
        val maximum = logits.maxOrNull() ?: 0f
        val exponents = FloatArray(logits.size) { kotlin.math.exp((logits[it] - maximum).toDouble()).toFloat() }
        val sum = exponents.sum().coerceAtLeast(1e-12f)
        return FloatArray(exponents.size) { exponents[it] / sum }
    }

    companion object {
        val LABELS = listOf(
            "normal_speech", "whispering", "shouting", "screaming", "crying", "agitated_speech",
            "laughing", "sharp_impacts", "door_slamming", "glass_breaking", "background_noise",
            "vehicle_noise", "silence",
        )
    }
}
