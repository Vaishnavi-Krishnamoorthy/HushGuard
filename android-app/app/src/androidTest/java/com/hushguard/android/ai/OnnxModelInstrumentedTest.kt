package com.hushguard.android.ai

import androidx.test.core.app.ApplicationProvider
import android.content.Context
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class OnnxModelInstrumentedTest {
    @Test
    fun bundledModelLoadsAndReturnsThirteenFiniteProbabilities() {
        val context = ApplicationProvider.getApplicationContext<Context>()
        OnnxDistressClassifier(context).use { classifier ->
            val prediction = classifier.predict(
                FloatArray(AudioFeatureExtractor.WINDOW_SAMPLES),
                evidenceStartSample = 0L,
                evidenceEndSample = AudioFeatureExtractor.WINDOW_SAMPLES.toLong(),
            )

            assertEquals(13, prediction.probabilities.size)
            assertTrue(prediction.confidence in 0f..1f)
            assertTrue(prediction.probabilities.values.all(Float::isFinite))
            assertEquals(1f, prediction.probabilities.values.sum(), 0.001f)
            assertEquals(AudioFeatureExtractor.MODEL_VERSION, prediction.modelVersion)
            assertTrue(prediction.classification in OnnxDistressClassifier.LABELS)
            assertEquals(13, OnnxDistressClassifier.LABELS.size)
        }
    }
}
