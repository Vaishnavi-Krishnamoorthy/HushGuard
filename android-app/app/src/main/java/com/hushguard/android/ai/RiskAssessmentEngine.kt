package com.hushguard.android.ai

import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min

data class RiskAssessment(
    val classification: String,
    val confidence: Float,
    val riskScore: Float,
    val riskLevel: String,
    val detectedEvents: List<String>,
    val shouldAlert: Boolean,
    val secondaryAssessmentRequired: Boolean,
    val pipelineStage: String,
)

/** Stateful port of the AI branch's DETECT → VERIFY → ASSESS → ALERT policy. */
class RiskAssessmentEngine {
    private data class Observation(
        val at: Long,
        val evidenceStartSample: Long,
        val evidenceEndSample: Long,
        val label: String,
        val confidence: Float,
        val verified: Boolean,
        val benignCounter: Boolean,
        val noiseFloor: Float,
        val rawRms: Float,
        val hasActivity: Boolean,
        val nearSilent: Boolean,
        var episodeId: Long? = null,
    )

    private val history = ArrayDeque<Observation>()
    private var nextEpisodeId = 0L
    private var activeEpisodeId: Long? = null
    private var activeEpisodeStartSample: Long? = null
    private var cessationEvidenceEndSample: Long? = null
    private var previousScore = 0f
    private var previousLevel = "NORMAL"
    private var hysteresisRemaining = 0

    fun reset() {
        history.clear()
        nextEpisodeId = 0L
        activeEpisodeId = null
        activeEpisodeStartSample = null
        cessationEvidenceEndSample = null
        previousScore = 0f
        previousLevel = "NORMAL"
        hysteresisRemaining = 0
    }

    fun evaluate(prediction: WindowPrediction): RiskAssessment {
        val now = prediction.timestamp
        val evidenceStart = prediction.evidenceStartSample
        val evidenceEnd = prediction.evidenceEndSample
        require(evidenceStart >= 0L && evidenceEnd > evidenceStart) { "Audio evidence interval is invalid." }
        require(evidenceEnd - evidenceStart <= AudioFeatureExtractor.WINDOW_SAMPLES) { "Audio evidence exceeds one inference window." }
        while (history.isNotEmpty() && now - history.first().at > HORIZON_MS) history.removeFirst()
        val label = prediction.classification
        val confidence = prediction.confidence
        val prepared = prediction.features.prepared
        val isDistress = label in DISTRESS
        val hasActivity = prediction.features.vad.hasActivity
        val quietWindow = prepared.nearSilent && !hasActivity
        val verified = !quietWindow && isDistress && confidence >= MIN_CONFIDENCE
        val benignCounter = label in setOf("normal_speech", "laughing") && confidence >= BENIGN_CONFIDENCE
        val snr = prepared.rawRms / max(prepared.noiseFloorRms, 1e-6f)
        val noisy = prepared.noiseFloorRms >= NOISE_FLOOR_HIGH || (snr < 1.8f && prepared.rawRms > 0.01f)
        val observation = Observation(
            at = now,
            evidenceStartSample = evidenceStart,
            evidenceEndSample = evidenceEnd,
            label = label,
            confidence = confidence,
            verified = verified,
            benignCounter = benignCounter,
            noiseFloor = prepared.noiseFloorRms,
            rawRms = prepared.rawRms,
            hasActivity = hasActivity,
            nearSilent = prepared.nearSilent,
        )
        assignEventEpisode(observation)
        history.addLast(observation)
        while (history.size > 12) history.removeFirst()

        val recent = history.toList()
        val verifiedEvents = independentDistressEvents(recent)
        val verifiedClasses = verifiedEvents.map { it.label }
        val verifiedSet = verifiedClasses.toSet()
        val benignCount = recent.count { it.benignCounter }
        val orderedEvents = recent.asReversed().filter { it.verified || it.label == label }.map { it.label }.distinct().take(20).ifEmpty { listOf(label) }

        val weight = SEVERITY[label] ?: 0.05f
        var rawScore = if (!verified) min(0.18f, weight * confidence * 0.35f) else weight * (0.55f + 0.45f * confidence)
        if (verifiedEvents.size == 1 && label in SINGLE_SUPPRESSED) rawScore = min(rawScore, 0.48f)
        else if (verifiedEvents.size == 1 && label in setOf("screaming", "glass_breaking")) rawScore = min(rawScore, 0.64f)

        var temporalBonus = 0f
        if (verifiedEvents.size >= 2) {
            val decayedSum = verifiedEvents.sumOf { item ->
                val ageSeconds = max(0L, now - item.at) / 1000.0
                (SEVERITY[item.label] ?: 0.3f) * item.confidence * exp(-ageSeconds / 8.0)
            }.toFloat()
            temporalBonus = min(0.32f, 0.10f * (verifiedEvents.size - 1) + 0.08f * decayedSum)
        }

        var comboBonus = 0f
        val vocal = setOf("screaming", "shouting", "agitated_speech", "crying")
        if ("glass_breaking" in verifiedSet && verifiedSet.any { it in vocal }) comboBonus = max(comboBonus, 0.25f)
        if ("door_slamming" in verifiedSet && verifiedSet.any { it in setOf("screaming", "shouting", "agitated_speech") }) comboBonus = max(comboBonus, 0.22f)
        if ("sharp_impacts" in verifiedSet && verifiedSet.any { it in vocal }) comboBonus = max(comboBonus, 0.22f)
        if (verifiedClasses.count { it == "screaming" } >= 2) comboBonus = max(comboBonus, 0.22f)
        if (verifiedClasses.count { it == "agitated_speech" } >= 2 && verifiedSet.any { it in setOf("shouting", "screaming") }) comboBonus = max(comboBonus, 0.18f)
        if (verifiedClasses.count { it == "crying" } >= 3 && verifiedSet.any { it in setOf("whispering", "agitated_speech", "sharp_impacts") }) comboBonus = max(comboBonus, 0.16f)

        var suppression = 0f
        if (benignCount > 0 && "screaming" !in verifiedSet && "glass_breaking" !in verifiedSet) {
            val laughter = recent.count { it.label == "laughing" && it.confidence >= 0.55f }
            if (laughter > 0) suppression += min(0.30f, 0.18f * laughter)
            else if (!verified && benignCount >= 2) suppression += 0.12f
        }
        val noisePenalty = if (noisy && verified && label != "screaming") 0.15f else 0f
        val candidate = (rawScore + temporalBonus + comboBonus - suppression - noisePenalty).coerceIn(0f, 1f)
        var finalScore: Float
        if (candidate >= previousScore) {
            finalScore = candidate
            if (levelFor(finalScore) in setOf("ELEVATED", "HIGH", "CRITICAL")) hysteresisRemaining = 3
        } else if (hysteresisRemaining > 0 && previousLevel in setOf("ELEVATED", "HIGH", "CRITICAL")) {
            finalScore = max(candidate, previousScore - 0.12f)
            if (label == "laughing" && confidence >= 0.65f) finalScore = min(finalScore, candidate + 0.08f)
            hysteresisRemaining--
        } else {
            finalScore = max(candidate, previousScore - 0.24f)
        }
        finalScore = ((finalScore.coerceIn(0f, 1f) * 10_000).toInt() / 10_000f)
        var level = levelFor(finalScore)
        val multiWindowConfirmed = verifiedEvents.size >= 2
        if (!multiWindowConfirmed && level in setOf("HIGH", "CRITICAL")) {
            level = "ELEVATED"
            finalScore = min(finalScore, 0.67f)
        }
        previousScore = finalScore
        previousLevel = level
        val shouldAlert = level in setOf("HIGH", "CRITICAL") && multiWindowConfirmed && (verified || hysteresisRemaining > 0)
        val secondary = level == "ELEVATED" || (verified && !shouldAlert) || (level == "HIGH" && !shouldAlert)
        return RiskAssessment(
            classification = label,
            confidence = confidence,
            riskScore = finalScore,
            riskLevel = level,
            detectedEvents = orderedEvents,
            shouldAlert = shouldAlert,
            secondaryAssessmentRequired = secondary,
            pipelineStage = when { shouldAlert -> "ALERT"; secondary -> "ASSESS"; verified -> "VERIFY"; else -> "DETECT" },
        )
    }

    /** Uses captured sample positions so inference latency cannot change event boundaries. */
    private fun assignEventEpisode(observation: Observation) {
        if (observation.verified) {
            val activeStart = activeEpisodeStartSample
            val cessationEnd = cessationEvidenceEndSample
            val startsAfterEpisode = activeStart != null && observation.evidenceStartSample >= activeStart
            val startsAfterCessation = cessationEnd != null && startsAfterEpisode &&
                observation.evidenceStartSample >= cessationEnd && observation.evidenceEndSample > cessationEnd

            if (activeEpisodeId == null || startsAfterCessation) {
                nextEpisodeId += 1
                activeEpisodeId = nextEpisodeId
                activeEpisodeStartSample = observation.evidenceStartSample
                cessationEvidenceEndSample = null
            }
            observation.episodeId = activeEpisodeId
            return
        }

        val activeStart = activeEpisodeStartSample
        if (activeEpisodeId != null && activeStart != null &&
            observation.nearSilent && !observation.hasActivity &&
            observation.evidenceStartSample >= activeStart
        ) {
            cessationEvidenceEndSample = max(cessationEvidenceEndSample ?: Long.MIN_VALUE, observation.evidenceEndSample)
        }
    }

    private fun independentDistressEvents(observations: List<Observation>): List<Observation> {
        val episodes = linkedMapOf<Long, Observation>()
        observations.filter { it.verified }.forEach { item ->
            val episode = item.episodeId ?: return@forEach
            val previous = episodes[episode]
            if (previous == null || item.confidence > previous.confidence) episodes[episode] = item
        }
        return episodes.values.toList()
    }

    private fun levelFor(score: Float): String = when {
        score >= 0.85f -> "CRITICAL"
        score >= 0.68f -> "HIGH"
        score >= 0.42f -> "ELEVATED"
        score >= 0.20f -> "LOW"
        else -> "NORMAL"
    }

    companion object {
        private const val HORIZON_MS = 15_000L
        private const val MIN_CONFIDENCE = 0.52f
        private const val BENIGN_CONFIDENCE = 0.60f
        private const val NOISE_FLOOR_HIGH = 0.12f
        private val DISTRESS = setOf("screaming", "shouting", "agitated_speech", "crying", "glass_breaking", "sharp_impacts", "door_slamming", "whispering")
        private val SINGLE_SUPPRESSED = setOf("shouting", "laughing", "door_slamming", "sharp_impacts", "crying", "whispering")
        private val SEVERITY = mapOf(
            "screaming" to 0.92f, "glass_breaking" to 0.78f, "shouting" to 0.62f,
            "agitated_speech" to 0.58f, "sharp_impacts" to 0.48f, "crying" to 0.46f,
            "door_slamming" to 0.40f, "whispering" to 0.30f, "vehicle_noise" to 0.05f,
            "background_noise" to 0.03f, "laughing" to 0.02f, "normal_speech" to 0.02f, "silence" to 0f,
        )
    }
}
