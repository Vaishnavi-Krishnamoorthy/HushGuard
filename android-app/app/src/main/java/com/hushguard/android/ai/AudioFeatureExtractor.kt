package com.hushguard.android.ai

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.exp
import kotlin.math.ln
import kotlin.math.log10
import kotlin.math.max
import kotlin.math.min
import kotlin.math.pow
import kotlin.math.sqrt

/**
 * Kotlin port of ai-engine/src/hushguard_ai/audio/{preprocessing,features,vad}.py.
 * ONNX input order and dimensions are model contract: mel_spec [1,1,64,126], mfcc [1,3,40,126].
 */
object AudioFeatureExtractor {
    const val SAMPLE_RATE = 16_000
    const val WINDOW_SAMPLES = 32_000
    const val HOP_SAMPLES = 8_000
    const val MEL_BANDS = 64
    const val MFCC_COEFFICIENTS = 40
    const val FRAMES = 126
    const val MODEL_VERSION = "1.0.0"

    data class VadSummary(
        val hasActivity: Boolean,
        val hasVoiceLikeActivity: Boolean,
        val activeFrameRatio: Float,
        val voicedFrameRatio: Float,
        val meanFrameDb: Float,
        val peakFrameDb: Float,
        val transientCrestFactor: Float,
    )

    data class PreparedSignal(
        val waveform: FloatArray,
        val rawWaveform: FloatArray,
        val rawRms: Float,
        val rawDbfs: Float,
        val noiseFloorRms: Float,
        val nearSilent: Boolean,
    )

    data class InferenceFeatures(
        /** Flattened in C order as [1,1,64,126]. */
        val mel: FloatArray,
        /** Flattened in C order as [1,3,40,126]. */
        val mfcc: FloatArray,
        val prepared: PreparedSignal,
        val vad: VadSummary,
    )

    private data class MelFeatures(val normalized: Array<DoubleArray>, val decibels: Array<DoubleArray>)

    fun extract(input: FloatArray): InferenceFeatures {
        val prepared = preprocess(input)
        val melFeatures = logMel(prepared.waveform, prepared.nearSilent)
        val mfcc3d = mfccStack(melFeatures.decibels, prepared.nearSilent)
        val vad = detectActivity(prepared.rawWaveform)
        return InferenceFeatures(
            mel = FloatArray(MEL_BANDS * FRAMES).also { out ->
                var i = 0
                for (band in 0 until MEL_BANDS) for (frame in 0 until FRAMES) out[i++] = melFeatures.normalized[band][frame].toFloat()
            },
            mfcc = FloatArray(3 * MFCC_COEFFICIENTS * FRAMES).also { out ->
                var i = 0
                for (channel in 0..2) for (coefficient in 0 until MFCC_COEFFICIENTS) for (frame in 0 until FRAMES) {
                    out[i++] = mfcc3d[channel][coefficient][frame].toFloat()
                }
            },
            prepared = prepared,
            vad = vad,
        )
    }

    fun preprocess(input: FloatArray): PreparedSignal {
        val audio = fitWindow(input)
        var mean = 0.0
        for (sample in audio) mean += sample
        mean /= audio.size
        val raw = FloatArray(audio.size) { (audio[it] - mean).toFloat() }
        var sumSquares = 0.0
        var peak = 0.0
        for (sample in raw) {
            val value = sample.toDouble()
            sumSquares += value * value
            peak = max(peak, abs(value))
        }
        val rawRms = sqrt(sumSquares / max(1, raw.size))
        val nearSilent = rawRms < 0.005
        val dbfs = 20.0 * log10(max(rawRms, 1e-8))
        if (nearSilent) return PreparedSignal(raw.copyOf(), raw, rawRms.toFloat(), dbfs.toFloat(), rawRms.toFloat(), true)

        val (denoised, estimatedFloor) = spectralGate(raw)
        var cleanedSquares = 0.0
        for (sample in denoised) cleanedSquares += sample.toDouble() * sample
        val cleanedRms = sqrt(cleanedSquares / denoised.size)
        val targetRms = 10.0.pow(-20.0 / 20.0)
        val gain = if (cleanedRms > 1e-6) min(targetRms / cleanedRms, 8.0) else 1.0
        val output = FloatArray(denoised.size) { (denoised[it] * gain).toFloat() }
        val outputPeak = output.maxOf { abs(it.toDouble()) }
        if (outputPeak > 0.98) {
            val limiter = 0.98 / outputPeak
            for (i in output.indices) output[i] = (output[i] * limiter).toFloat()
        }
        return PreparedSignal(output, raw, rawRms.toFloat(), dbfs.toFloat(), estimatedFloor, false)
    }

    private fun fitWindow(input: FloatArray): FloatArray {
        val safe = input.map { if (it.isFinite()) it.coerceIn(-1f, 1f) else 0f }.toFloatArray()
        if (safe.size == WINDOW_SAMPLES) return safe
        if (safe.size > WINDOW_SAMPLES) {
            val start = (safe.size - WINDOW_SAMPLES) / 2
            return safe.copyOfRange(start, start + WINDOW_SAMPLES)
        }
        return FloatArray(WINDOW_SAMPLES).also { safe.copyInto(it) }
    }

    private fun spectralGate(input: FloatArray): Pair<FloatArray, Float> {
        val nFft = 512
        val hop = 128
        if (input.size < nFft || input.all { abs(it) < 1e-12 }) return input.copyOf() to 0f
        val frames = 1 + input.size / hop
        val real = Array(frames) { DoubleArray(nFft) }
        val imag = Array(frames) { DoubleArray(nFft) }
        val magnitudes = Array(nFft / 2 + 1) { DoubleArray(frames) }
        val frameEnergy = DoubleArray(frames)
        for (frame in 0 until frames) {
            val center = frame * hop
            val start = center - nFft / 2
            for (n in 0 until nFft) {
                val sample = input[reflect(start + n, input.size)].toDouble()
                val window = 0.5 - 0.5 * cos(2.0 * PI * n / nFft)
                real[frame][n] = sample * window
            }
            fft(real[frame], imag[frame], inverse = false)
            var energy = 0.0
            for (bin in 0..nFft / 2) {
                val magnitude = sqrt(real[frame][bin] * real[frame][bin] + imag[frame][bin] * imag[frame][bin])
                magnitudes[bin][frame] = magnitude
                energy += magnitude * magnitude
            }
            frameEnergy[frame] = energy / (nFft / 2 + 1)
        }

        val p20 = percentile(frameEnergy, 20.0)
        val p80 = percentile(frameEnergy, 80.0)
        val noise = DoubleArray(nFft / 2 + 1)
        if (p80 > 2.5 * max(p20, 1e-12)) {
            val quiet = frameEnergy.indices.filter { frameEnergy[it] <= max(p20, 1e-12) }
            for (bin in noise.indices) noise[bin] = quiet.map { magnitudes[bin][it] }.average()
        } else {
            val p15 = DoubleArray(noise.size) { bin -> percentile(magnitudes[bin], 15.0) }
            val cap = percentile(p15, 50.0) * 1.25
            for (bin in noise.indices) noise[bin] = min(p15[bin], cap)
        }
        val noiseRms = sqrt(noise.sumOf { it * it } / noise.size) / sqrt(nFft.toDouble())
        val alpha = 1.0 + 0.8 * 0.75
        val gain = Array(noise.size) { DoubleArray(frames) }
        for (bin in gain.indices) for (frame in 0 until frames) {
            val mag = magnitudes[bin][frame]
            val power = max(mag * mag - (noise[bin] * alpha).pow(2), 0.0) / max(mag * mag, 1e-12)
            gain[bin][frame] = sqrt(power).coerceIn(0.12, 1.0)
        }
        for (bin in gain.indices) {
            val row = gain[bin].copyOf()
            for (frame in 0 until frames) {
                gain[bin][frame] = 0.2 * (row.getOrElse(frame - 1) { 0.0 }) + 0.6 * row[frame] + 0.2 * row.getOrElse(frame + 1) { 0.0 }
            }
        }

        val paddedLength = (frames - 1) * hop + nFft
        val accum = DoubleArray(paddedLength)
        val weights = DoubleArray(paddedLength)
        for (frame in 0 until frames) {
            val ir = DoubleArray(nFft)
            val ii = DoubleArray(nFft)
            for (bin in 0..nFft / 2) {
                ir[bin] = real[frame][bin] * gain[bin][frame]
                ii[bin] = imag[frame][bin] * gain[bin][frame]
                if (bin > 0 && bin < nFft / 2) {
                    ir[nFft - bin] = ir[bin]
                    ii[nFft - bin] = -ii[bin]
                }
            }
            fft(ir, ii, inverse = true)
            val offset = frame * hop
            for (n in 0 until nFft) {
                val window = 0.5 - 0.5 * cos(2.0 * PI * n / nFft)
                accum[offset + n] += ir[n] * window
                weights[offset + n] += window * window
            }
        }
        val center = nFft / 2
        return FloatArray(input.size) { index ->
            val position = index + center
            if (weights[position] > 1e-10) (accum[position] / weights[position]).toFloat() else 0f
        } to noiseRms.toFloat()
    }

    private fun logMel(signal: FloatArray, nearSilent: Boolean): MelFeatures {
        val nFft = 1024
        val hop = 256
        val windowSize = 512
        val filters = melFilters()
        val logMel = Array(MEL_BANDS) { DoubleArray(FRAMES) }
        val emphasized = FloatArray(signal.size)
        if (signal.isNotEmpty()) emphasized[0] = signal[0]
        for (i in 1 until signal.size) emphasized[i] = (signal[i] - 0.97f * signal[i - 1])

        for (frame in 0 until FRAMES) {
            val center = frame * hop
            val start = center - nFft / 2 + windowSize / 2
            val real = DoubleArray(nFft)
            val imag = DoubleArray(nFft)
            for (n in 0 until windowSize) {
                val hann = 0.5 - 0.5 * cos(2.0 * PI * n / windowSize)
                real[n] = emphasized[reflect(start + n, emphasized.size)].toDouble() * hann
            }
            fft(real, imag, inverse = false)
            val power = DoubleArray(nFft / 2 + 1) { bin -> real[bin] * real[bin] + imag[bin] * imag[bin] }
            for (band in 0 until MEL_BANDS) {
                var energy = 0.0
                for (bin in power.indices) energy += filters[band][bin] * power[bin]
                logMel[band][frame] = 10.0 * log10(max(energy + 1e-10, 1e-10))
            }
        }
        val maxDb = logMel.maxOf { it.maxOrNull() ?: -80.0 }
        val decibels = Array(MEL_BANDS) { band -> DoubleArray(FRAMES) { frame -> max(logMel[band][frame], maxDb - 80.0) } }
        if (nearSilent) return MelFeatures(Array(MEL_BANDS) { DoubleArray(FRAMES) { -3.0 } }, decibels)
        var mean = 0.0
        for (row in decibels) for (value in row) mean += value
        mean /= MEL_BANDS * FRAMES
        var variance = 0.0
        for (row in decibels) for (value in row) variance += (value - mean) * (value - mean)
        val std = sqrt(variance / (MEL_BANDS * FRAMES)).coerceAtLeast(1e-5)
        val normalized = Array(MEL_BANDS) { band -> DoubleArray(FRAMES) { frame -> ((decibels[band][frame] - mean) / std).toFloat().toDouble() } }
        return MelFeatures(normalized, decibels)
    }

    private fun melFilters(): Array<DoubleArray> {
        val lowMel = hzToSlaneyMel(50.0)
        val highMel = hzToSlaneyMel(8_000.0)
        val points = DoubleArray(MEL_BANDS + 2) { i -> slaneyMelToHz(lowMel + (highMel - lowMel) * i / (MEL_BANDS + 1)) }
        return Array(MEL_BANDS) { band ->
            val left = points[band]
            val center = points[band + 1]
            val right = points[band + 2]
            val norm = 2.0 / max(right - left, 1e-12)
            DoubleArray(513) { bin ->
                val hz = SAMPLE_RATE.toDouble() * bin / 1024.0
                val rising = (hz - left) / max(center - left, 1e-12)
                val falling = (right - hz) / max(right - center, 1e-12)
                max(0.0, min(rising, falling)) * norm
            }
        }
    }

    private fun hzToSlaneyMel(hz: Double): Double {
        val fSp = 200.0 / 3.0
        val minLogHz = 1_000.0
        val minLogMel = minLogHz / fSp
        val logStep = ln(6.4) / 27.0
        return if (hz < minLogHz) hz / fSp else minLogMel + ln(hz / minLogHz) / logStep
    }

    private fun slaneyMelToHz(mel: Double): Double {
        val fSp = 200.0 / 3.0
        val minLogHz = 1_000.0
        val minLogMel = minLogHz / fSp
        val logStep = ln(6.4) / 27.0
        return if (mel < minLogMel) mel * fSp else minLogHz * exp(logStep * (mel - minLogMel))
    }

    private fun mfccStack(mel: Array<DoubleArray>, nearSilent: Boolean): Array<Array<DoubleArray>> {
        if (nearSilent) return Array(3) { Array(MFCC_COEFFICIENTS) { DoubleArray(FRAMES) } }
        val raw = Array(MFCC_COEFFICIENTS) { DoubleArray(FRAMES) }
        val nMels = MEL_BANDS
        for (coefficient in 0 until MFCC_COEFFICIENTS) {
            val scale = if (coefficient == 0) sqrt(1.0 / nMels) else sqrt(2.0 / nMels)
            for (frame in 0 until FRAMES) {
                var value = 0.0
                for (band in 0 until nMels) {
                    value += mel[band][frame] * cos(PI / nMels * (band + 0.5) * coefficient)
                }
                raw[coefficient][frame] = scale * value
            }
        }
        val delta = delta(raw, order = 1)
        val delta2 = delta(raw, order = 2)
        return arrayOf(standardize(raw), standardize(delta), standardize(delta2))
    }

    private fun delta(values: Array<DoubleArray>, order: Int): Array<DoubleArray> {
        val weights = if (order == 1) doubleArrayOf(-0.2, -0.1, 0.0, 0.1, 0.2) else doubleArrayOf(2.0 / 7, -1.0 / 7, -2.0 / 7, -1.0 / 7, 2.0 / 7)
        return Array(values.size) { row -> DoubleArray(FRAMES) { frame ->
            var sum = 0.0
            for (offset in -2..2) sum += weights[offset + 2] * values[row][(frame + offset).coerceIn(0, FRAMES - 1)]
            sum
        } }
    }

    private fun standardize(values: Array<DoubleArray>): Array<DoubleArray> = Array(values.size) { row ->
        val mean = values[row].average()
        val std = sqrt(values[row].sumOf { (it - mean) * (it - mean) } / FRAMES).coerceAtLeast(1e-5)
        DoubleArray(FRAMES) { (values[row][it] - mean) / std }
    }

    private fun detectActivity(audio: FloatArray): VadSummary {
        val frameLength = 400
        val hop = 160
        if (audio.size < frameLength || audio.maxOf { abs(it) } < 1e-6f) {
            return VadSummary(false, false, 0f, 0f, -120f, -120f, 0f)
        }
        val frameCount = 1 + (audio.size - frameLength) / hop
        val levels = DoubleArray(frameCount)
        val zcr = DoubleArray(frameCount)
        val framed = Array(frameCount) { frame ->
            val start = frame * hop
            FloatArray(frameLength) { audio[start + it] }
        }
        for (frame in 0 until frameCount) {
            val values = framed[frame]
            var energy = 0.0
            var crossings = 0
            for (i in values.indices) {
                energy += values[i].toDouble() * values[i]
                if (i > 0 && (values[i] < 0f) != (values[i - 1] < 0f)) crossings++
            }
            val rms = sqrt(energy / frameLength + 1e-12)
            levels[frame] = 20.0 * log10(max(rms, 1e-8))
            zcr[frame] = crossings.toDouble() / (frameLength - 1)
        }
        val threshold = max(-42.0, min(percentile(levels, 15.0) + 6.0, -24.0))
        val active = levels.map { it > threshold }
        val activeRatio = active.count { it }.toDouble() / frameCount
        var voiced = 0
        for (frame in 0 until frameCount) {
            if (!active[frame] || zcr[frame] > 0.45) continue
            // scipy/librosa VAD uses the frame's 400-point Hann-windowed rFFT flatness.
            val flatness = spectralFlatness400(framed[frame])
            if (flatness <= 0.65) voiced++
        }
        val voicedRatio = voiced.toDouble() / frameCount
        var totalEnergy = 0.0
        var peak = 0.0
        for (sample in audio) {
            totalEnergy += sample.toDouble() * sample
            peak = max(peak, abs(sample.toDouble()))
        }
        val overallRms = sqrt(totalEnergy / audio.size + 1e-8)
        val crest = peak / overallRms
        val peakDb = levels.maxOrNull() ?: -120.0
        val hasTransient = crest >= 5.5 && peakDb > -32.0
        return VadSummary(activeRatio >= 0.12 || hasTransient, voicedRatio >= 0.12, activeRatio.toFloat(), voicedRatio.toFloat(), levels.average().toFloat(), peakDb.toFloat(), crest.toFloat())
    }

    private fun spectralFlatness400(frame: FloatArray): Double {
        val n = frame.size
        val powers = DoubleArray(n / 2 + 1)
        for (k in powers.indices) {
            var real = 0.0
            var imag = 0.0
            for (i in 0 until n) {
                val window = 0.5 - 0.5 * cos(2.0 * PI * i / (n - 1))
                val value = frame[i] * window
                val angle = -2.0 * PI * k * i / n
                real += value * cos(angle)
                imag += value * kotlin.math.sin(angle)
            }
            powers[k] = real * real + imag * imag + 1e-12
        }
        val geometric = exp(powers.sumOf { ln(it) } / powers.size)
        return geometric / max(powers.average(), 1e-12)
    }

    private fun percentile(values: DoubleArray, percentile: Double): Double {
        if (values.isEmpty()) return 0.0
        val sorted = values.sorted()
        val position = (percentile / 100.0 * (sorted.size - 1)).coerceIn(0.0, sorted.size - 1.0)
        val lower = position.toInt()
        val upper = min(lower + 1, sorted.lastIndex)
        val fraction = position - lower
        return sorted[lower] * (1.0 - fraction) + sorted[upper] * fraction
    }

    private fun reflect(index: Int, size: Int): Int {
        if (size <= 1) return 0
        var value = index
        while (value < 0 || value >= size) value = if (value < 0) -value else 2 * size - 2 - value
        return value
    }

    private fun fft(real: DoubleArray, imag: DoubleArray, inverse: Boolean) {
        val n = real.size
        var j = 0
        for (i in 1 until n) {
            var bit = n shr 1
            while (j and bit != 0) { j = j xor bit; bit = bit shr 1 }
            j = j xor bit
            if (i < j) {
                val r = real[i]; real[i] = real[j]; real[j] = r
                val im = imag[i]; imag[i] = imag[j]; imag[j] = im
            }
        }
        var length = 2
        while (length <= n) {
            val angle = (if (inverse) 2.0 else -2.0) * PI / length
            val wLenR = cos(angle)
            val wLenI = kotlin.math.sin(angle)
            var start = 0
            while (start < n) {
                var wr = 1.0
                var wi = 0.0
                for (offset in 0 until length / 2) {
                    val even = start + offset
                    val odd = even + length / 2
                    val tr = wr * real[odd] - wi * imag[odd]
                    val ti = wr * imag[odd] + wi * real[odd]
                    real[odd] = real[even] - tr
                    imag[odd] = imag[even] - ti
                    real[even] += tr
                    imag[even] += ti
                    val nextWr = wr * wLenR - wi * wLenI
                    wi = wr * wLenI + wi * wLenR
                    wr = nextWr
                }
                start += length
            }
            length = length shl 1
        }
        if (inverse) for (i in 0 until n) { real[i] /= n; imag[i] /= n }
    }
}
