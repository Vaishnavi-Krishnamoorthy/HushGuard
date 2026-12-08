"""DETECT -> VERIFY -> ASSESS -> ALERT false-positive prevention risk engine."""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum

from hushguard_ai.config import (
    BENIGN_CLASSES,
    DISTRESS_CLASSES,
    HIGH_SEVERITY_CLASSES,
    EngineConfig,
    RiskConfig,
)
from hushguard_ai.inference.classifier import ClassificationOutput


class RiskLevel(str, Enum):
    NORMAL = "NORMAL"
    LOW = "LOW"
    ELEVATED = "ELEVATED"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


SINGLE_EVENT_SUPPRESSED_CLASSES: frozenset[str] = frozenset(
    {"shouting", "laughing", "door_slamming", "sharp_impacts", "crying", "whispering"}
)

LEVEL_ORDER: tuple[RiskLevel, ...] = (
    RiskLevel.NORMAL,
    RiskLevel.LOW,
    RiskLevel.ELEVATED,
    RiskLevel.HIGH,
    RiskLevel.CRITICAL,
)


@dataclass(slots=True)
class _WindowObservation:
    timestamp: datetime
    evidence_start: datetime
    evidence_end: datetime
    classification: str
    confidence: float
    verified_distress: bool
    is_benign_counter: bool
    noise_floor_rms: float
    raw_dbfs: float
    has_activity: bool
    near_silent: bool
    episode_id: int | None = None


@dataclass(slots=True)
class RiskAssessment:
    """Interpretable output of the 4-stage DETECT -> VERIFY -> ASSESS -> ALERT pipeline."""

    classification: str
    confidence: float
    risk_score: float
    risk_level: RiskLevel
    detected_events: list[str]
    timestamp: datetime
    model_version: str
    secondary_assessment_required: bool
    should_alert: bool
    pipeline_stage: str
    reasons: list[str] = field(default_factory=list)


class RiskAssessmentEngine:
    """Stateful temporal & contextual risk engine preventing single-event false emergencies."""

    def __init__(self, config: EngineConfig | None = None) -> None:
        self.engine_config = config or EngineConfig.from_json()
        self.cfg: RiskConfig = self.engine_config.risk_engine
        self._history: deque[_WindowObservation] = deque(maxlen=self.cfg.window_buffer_size)
        self._last_risk_score: float = 0.0
        self._last_risk_level: RiskLevel = RiskLevel.NORMAL
        self._hysteresis_hold_remaining: int = 0
        self._next_episode_id = 0
        self._active_episode_id: int | None = None
        self._active_episode_start: datetime | None = None
        self._cessation_evidence_end: datetime | None = None

    def reset(self) -> None:
        self._history.clear()
        self._last_risk_score = 0.0
        self._last_risk_level = RiskLevel.NORMAL
        self._hysteresis_hold_remaining = 0
        self._next_episode_id = 0
        self._active_episode_id = None
        self._active_episode_start = None
        self._cessation_evidence_end = None

    def _score_to_level(self, score: float) -> RiskLevel:
        th = self.cfg.risk_thresholds
        if score >= th["CRITICAL"]:
            return RiskLevel.CRITICAL
        if score >= th["HIGH"]:
            return RiskLevel.HIGH
        if score >= th["ELEVATED"]:
            return RiskLevel.ELEVATED
        if score >= th["LOW"]:
            return RiskLevel.LOW
        return RiskLevel.NORMAL

    def _prune_expired(self, now: datetime) -> None:
        horizon = self.cfg.temporal_horizon_seconds
        while self._history:
            age = (now - self._history[0].timestamp).total_seconds()
            if age > horizon or age < 0:
                self._history.popleft()
            else:
                break

    @staticmethod
    def _independent_distress_events(
        observations: list[_WindowObservation],
    ) -> list[_WindowObservation]:
        """Return one representative per verified acoustic episode, not per window."""
        episodes: dict[int, list[_WindowObservation]] = {}
        for item in observations:
            if not item.verified_distress or item.episode_id is None:
                continue
            episodes.setdefault(item.episode_id, []).append(item)
        return [
            max(items, key=lambda item: item.confidence)
            for items in episodes.values()
        ]

    def _assign_event_episode(self, observation: _WindowObservation) -> None:
        """Separate episodes only after a near-silent cessation and a later onset."""
        if observation.verified_distress:
            starts_after_episode = (
                self._active_episode_start is not None
                and observation.evidence_start >= self._active_episode_start
            )
            starts_after_cessation = (
                self._cessation_evidence_end is not None
                and starts_after_episode
                and observation.evidence_start >= self._cessation_evidence_end
                and observation.evidence_end > self._cessation_evidence_end
            )
            if self._active_episode_id is None or starts_after_cessation:
                self._next_episode_id += 1
                self._active_episode_id = self._next_episode_id
                self._active_episode_start = observation.evidence_start
                self._cessation_evidence_end = None
            observation.episode_id = self._active_episode_id
            return

        # A full near-silent, non-VAD window is the required acoustic evidence
        # that the prior event stopped. Mere non-overlap or a class change does
        # not end an episode. A later distress window must extend past the end
        # of this quiet interval before it can start another episode.
        if (
            self._active_episode_id is not None
            and self._active_episode_start is not None
            and observation.near_silent
            and not observation.has_activity
            and observation.evidence_start >= self._active_episode_start
        ):
            if self._cessation_evidence_end is None:
                self._cessation_evidence_end = observation.evidence_end
            else:
                self._cessation_evidence_end = max(
                    self._cessation_evidence_end,
                    observation.evidence_end,
                )

    def evaluate(
        self,
        prediction: ClassificationOutput,
        timestamp: datetime | None = None,
        *,
        evidence_start: datetime | None = None,
        evidence_end: datetime | None = None,
    ) -> RiskAssessment:
        """Run DETECT -> VERIFY -> ASSESS -> ALERT over the current acoustic window."""
        wall_now = datetime.now(timezone.utc)
        now = timestamp or wall_now
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        if now > wall_now + timedelta(seconds=30):
            raise ValueError("Risk timestamp cannot be more than 30 seconds in the future.")
        # Accepted clock skew must never leave risk observations in the future.
        now = min(now, wall_now)
        if self._history and now < self._history[-1].timestamp:
            now = self._history[-1].timestamp

        end = evidence_end or now
        start = evidence_start or (end - timedelta(seconds=2.0))
        if start.tzinfo is None:
            start = start.replace(tzinfo=timezone.utc)
        if end.tzinfo is None:
            end = end.replace(tzinfo=timezone.utc)
        if (
            start >= end
            or end > wall_now
            or (end - start).total_seconds() > self.engine_config.audio.window_seconds + 1e-6
        ):
            raise ValueError("Evidence interval must be positive, no longer than one window, and not future-dated.")
        self._prune_expired(now)

        reasons: list[str] = []
        cls = prediction.classification
        conf = float(prediction.confidence)
        noise_floor = float(prediction.preprocessed.estimated_noise_floor_rms)
        raw_rms = float(prediction.preprocessed.raw_rms)
        snr_ratio = raw_rms / max(noise_floor, 1e-6)
        has_activity = bool(prediction.vad.has_activity)

        # --- Stage 1: DETECT ---
        reasons.append(
            f"DETECT: Primary class '{cls}' (confidence={conf:.2f}, "
            f"raw_dBFS={prediction.features.raw_dbfs:.1f}, vad_active={has_activity})."
        )

        # --- Stage 2: VERIFY ---
        is_distress_candidate = cls in DISTRESS_CLASSES
        verified_distress = False
        is_benign_counter = cls in {"normal_speech", "laughing"} and conf >= self.cfg.benign_suppression_confidence

        if prediction.preprocessed.is_near_silent and not has_activity:
            reasons.append("VERIFY: Window is near-silent with no acoustic activity; no distress verified.")
        elif is_distress_candidate and conf < self.cfg.min_distress_confidence:
            reasons.append(
                f"VERIFY: Confidence {conf:.2f} below threshold {self.cfg.min_distress_confidence:.2f}; "
                "downgraded as unverified candidate."
            )
        elif is_distress_candidate:
            verified_distress = True
            reasons.append(
                f"VERIFY: Distress-relevant class '{cls}' passed confidence threshold ({conf:.2f})."
            )
        else:
            reasons.append(f"VERIFY: Benign/ambient class '{cls}' verified.")

        noisy_env = (noise_floor >= self.cfg.noise_floor_high_rms) or (snr_ratio < 1.8 and raw_rms > 0.01)
        if noisy_env and is_distress_candidate:
            reasons.append(
                f"VERIFY: Elevated ambient noise floor (rms={noise_floor:.3f}, snr={snr_ratio:.2f}); "
                "applying environmental noise attenuation."
            )

        obs = _WindowObservation(
            timestamp=now,
            evidence_start=start,
            evidence_end=end,
            classification=cls,
            confidence=conf,
            verified_distress=verified_distress,
            is_benign_counter=is_benign_counter,
            noise_floor_rms=noise_floor,
            raw_dbfs=prediction.features.raw_dbfs,
            has_activity=has_activity,
            near_silent=bool(prediction.preprocessed.is_near_silent),
        )
        previous_episode_ids = {
            item.episode_id
            for item in self._history
            if item.verified_distress and item.episode_id is not None
        }
        self._assign_event_episode(obs)
        self._history.append(obs)

        # --- Stage 3: ASSESS ---
        recent = list(self._history)
        verified_events = self._independent_distress_events(recent)
        independent_ids = {item.episode_id for item in verified_events}
        if verified_distress and obs.episode_id in previous_episode_ids:
            reasons.append(
                "VERIFY: This distress window belongs to an active acoustic episode; "
                "a new event requires verified cessation and a later onset."
            )
        episode_classes: dict[int, set[str]] = {}
        for item in recent:
            if item.verified_distress and item.episode_id is not None:
                episode_classes.setdefault(item.episode_id, set()).add(item.classification)
        verified_set = set().union(*episode_classes.values()) if episode_classes else set()
        benign_count = sum(1 for item in recent if item.is_benign_counter)

        # Collect ordered unique recent detected events (prefer verified distress + current class)
        detected_events: list[str] = []
        for item in reversed(recent):
            if (
                item.episode_id in independent_ids or item.classification == cls
            ) and item.classification not in detected_events:
                detected_events.append(item.classification)
        if not detected_events:
            detected_events = [cls]

        # Base severity from current window
        base_weight = self.cfg.class_severity_weights.get(cls, 0.05)
        if not verified_distress:
            raw_score = min(0.18, base_weight * conf * 0.35)
        else:
            raw_score = base_weight * (0.55 + 0.45 * conf)

        # Single-event false-positive prevention guard
        isolated_single_event = (
            verified_distress
            and len(verified_events) == 1
            and cls in SINGLE_EVENT_SUPPRESSED_CLASSES
        )
        if isolated_single_event:
            raw_score = min(raw_score, 0.48)
            reasons.append(
                f"ASSESS: Single isolated '{cls}' event without temporal corroboration; "
                "capped below HIGH/alert threshold."
            )
        elif verified_distress and len(verified_events) == 1 and cls in {"screaming", "glass_breaking"}:
            # Even a single screaming or glass_breaking window awaits secondary confirmation before HIGH/CRITICAL alert
            raw_score = min(raw_score, 0.64)
            reasons.append(
                f"ASSESS: Single '{cls}' window requires secondary temporal confirmation before emergency alert."
            )

        # Temporal persistence accumulation across decaying horizon
        temporal_bonus = 0.0
        if len(verified_events) >= 2:
            decayed_sum = 0.0
            for item in verified_events:
                age = max(0.0, (now - item.timestamp).total_seconds())
                weight = self.cfg.class_severity_weights.get(item.classification, 0.3)
                decayed_sum += weight * item.confidence * math.exp(-age / 8.0)
            temporal_bonus = min(0.32, 0.10 * max(0, len(verified_events) - 1) + 0.08 * decayed_sum)
            reasons.append(
                f"ASSESS: Temporal persistence across {len(verified_events)} verified distress episodes "
                f"(+{temporal_bonus:.2f})."
            )

        # Event combination rules (contextual multi-cue escalation)
        combo_bonus = 0.0
        vocal_distress = {"screaming", "shouting", "agitated_speech", "crying"}
        if "glass_breaking" in verified_set and (verified_set & vocal_distress):
            combo_bonus = max(combo_bonus, 0.25)
            reasons.append("ASSESS: High-risk combination 'glass_breaking' + vocal distress (+0.25).")
        if "door_slamming" in verified_set and (verified_set & {"screaming", "shouting", "agitated_speech"}):
            combo_bonus = max(combo_bonus, 0.22)
            reasons.append("ASSESS: High-risk combination 'door_slamming' + verbal escalation (+0.22).")
        if "sharp_impacts" in verified_set and (verified_set & vocal_distress):
            combo_bonus = max(combo_bonus, 0.22)
            reasons.append("ASSESS: High-risk combination 'sharp_impacts' + vocal distress (+0.22).")
        screaming_episode_count = sum("screaming" in classes for classes in episode_classes.values())
        agitated_episode_count = sum("agitated_speech" in classes for classes in episode_classes.values())
        crying_episode_count = sum("crying" in classes for classes in episode_classes.values())
        if screaming_episode_count >= 2:
            combo_bonus = max(combo_bonus, 0.22)
            reasons.append("ASSESS: Screaming detected across multiple independent episodes (+0.22).")
        if agitated_episode_count >= 2 and (
            "shouting" in verified_set or "screaming" in verified_set
        ):
            combo_bonus = max(combo_bonus, 0.18)
            reasons.append("ASSESS: Escalating agitated speech and shouting (+0.18).")
        if crying_episode_count >= 3 and (
            verified_set & {"whispering", "agitated_speech", "sharp_impacts"}
        ):
            combo_bonus = max(combo_bonus, 0.16)
            reasons.append("ASSESS: Sustained crying accompanied by secondary distress cues (+0.16).")

        # Contextual suppression: laughter or calm normal speech counters isolated shouting/impacts
        suppression_penalty = 0.0
        if benign_count > 0 and "screaming" not in verified_set and "glass_breaking" not in verified_set:
            # Laughter after/with shouting or impact strongly signals non-emergency social context
            laugh_count = sum(1 for item in recent if item.classification == "laughing" and item.confidence >= 0.55)
            if laugh_count > 0:
                suppression_penalty += min(0.30, 0.18 * laugh_count)
                reasons.append(
                    f"ASSESS: Contextual laughter suppression ({laugh_count} window(s), -{suppression_penalty:.2f})."
                )
            elif not verified_distress and benign_count >= 2:
                suppression_penalty += 0.12
                reasons.append("ASSESS: Benign normal speech context attenuating residual score (-0.12).")

        noise_penalty = self.cfg.noise_floor_penalty if (noisy_env and verified_distress and cls != "screaming") else 0.0
        candidate_score = max(
            0.0,
            min(1.0, raw_score + temporal_bonus + combo_bonus - suppression_penalty - noise_penalty),
        )

        # Hysteresis smoothing: hold elevated/high risk briefly before decaying on quiet/benign frames
        if candidate_score >= self._last_risk_score:
            final_score = candidate_score
            if self._score_to_level(final_score) in {RiskLevel.ELEVATED, RiskLevel.HIGH, RiskLevel.CRITICAL}:
                self._hysteresis_hold_remaining = self.cfg.hysteresis_hold_windows
        else:
            if self._hysteresis_hold_remaining > 0 and self._last_risk_level in {
                RiskLevel.ELEVATED,
                RiskLevel.HIGH,
                RiskLevel.CRITICAL,
            }:
                decayed = max(candidate_score, self._last_risk_score - self.cfg.hysteresis_decay_rate)
                # Strong laughter counter-evidence accelerates release of hysteresis
                if cls == "laughing" and conf >= 0.65:
                    decayed = min(decayed, candidate_score + 0.08)
                final_score = decayed
                self._hysteresis_hold_remaining -= 1
                reasons.append(
                    f"ASSESS: Hysteresis smoothing active (score={final_score:.2f}, "
                    f"hold_remaining={self._hysteresis_hold_remaining})."
                )
            else:
                final_score = max(candidate_score, self._last_risk_score - 2.0 * self.cfg.hysteresis_decay_rate)

        final_score = round(float(max(0.0, min(1.0, final_score))), 4)
        risk_level = self._score_to_level(final_score)

        # Hard safety invariants:
        # 1) Benign current event cannot initiate a new alert if no sustained high-risk distress remains
        # 2) One acoustic episode, regardless of window count, cannot trigger an emergency.
        multi_episode_confirmed = len(verified_events) >= 2
        if not multi_episode_confirmed and risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}:
            risk_level = RiskLevel.ELEVATED
            final_score = min(final_score, round(self.cfg.risk_thresholds["HIGH"] - 0.01, 4))
            reasons.append("ASSESS: Held below HIGH pending confirmation from a distinct event episode.")

        self._last_risk_score = final_score
        self._last_risk_level = risk_level

        # --- Stage 4: ALERT ---
        should_alert = (
            risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}
            and multi_episode_confirmed
            and (verified_distress or self._hysteresis_hold_remaining > 0)
        )
        secondary_assessment_required = (
            (risk_level == RiskLevel.ELEVATED)
            or (verified_distress and not should_alert)
            or (risk_level == RiskLevel.HIGH and not should_alert)
        )

        if should_alert:
            pipeline_stage = "ALERT"
            reasons.append(
                f"ALERT: Emergency threshold met ({risk_level.value}, score={final_score:.2f}); "
                "dispatching backend alert."
            )
        elif secondary_assessment_required:
            pipeline_stage = "ASSESS"
            reasons.append(
                f"ASSESS: Risk level {risk_level.value} (score={final_score:.2f}); "
                "secondary assessment required before emergency alert."
            )
        else:
            pipeline_stage = "VERIFY" if verified_distress else "DETECT"
            reasons.append(
                f"ASSESS: Normal/low risk ({risk_level.value}, score={final_score:.2f}); no alert."
            )

        return RiskAssessment(
            classification=cls,
            confidence=round(conf, 4),
            risk_score=final_score,
            risk_level=risk_level,
            detected_events=detected_events[:20],
            timestamp=now,
            model_version=prediction.model_version,
            secondary_assessment_required=secondary_assessment_required,
            should_alert=should_alert,
            pipeline_stage=pipeline_stage,
            reasons=reasons,
        )
