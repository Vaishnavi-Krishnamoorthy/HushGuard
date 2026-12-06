"""Automated tests for RiskAssessmentEngine (DETECT -> VERIFY -> ASSESS -> ALERT)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from hushguard_ai.risk.engine import RiskAssessmentEngine, RiskLevel
from tests.conftest import make_classification_output


def test_sustained_screaming_escalates_and_alerts() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    first = engine.evaluate(make_classification_output("screaming", 0.90), timestamp=t0)
    assert first.should_alert is False
    assert first.secondary_assessment_required is True
    assert first.risk_level == RiskLevel.ELEVATED

    second = engine.evaluate(
        make_classification_output("screaming", 0.92),
        timestamp=t0 + timedelta(seconds=1),
    )
    assert second.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}
    assert second.should_alert is True
    assert second.pipeline_stage == "ALERT"
    assert any("Sustained screaming" in r for r in second.reasons)


def test_dangerous_event_combinations_escalate_to_alert() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    r1 = engine.evaluate(make_classification_output("glass_breaking", 0.88), timestamp=t0)
    assert r1.should_alert is False

    r2 = engine.evaluate(
        make_classification_output("screaming", 0.89),
        timestamp=t0 + timedelta(seconds=1.5),
    )
    assert r2.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}
    assert r2.should_alert is True
    assert "glass_breaking" in r2.detected_events
    assert "screaming" in r2.detected_events
    assert any("glass_breaking" in r for r in r2.reasons)


def test_low_confidence_distress_is_not_verified() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    for step in range(3):
        res = engine.evaluate(
            make_classification_output("screaming", 0.35),
            timestamp=t0 + timedelta(seconds=step),
        )
        assert res.should_alert is False
        assert res.risk_level in {RiskLevel.NORMAL, RiskLevel.LOW}
        assert any("below threshold" in r for r in res.reasons)


def test_hysteresis_smooths_transient_silence_drop() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    engine.evaluate(make_classification_output("screaming", 0.91), timestamp=t0)
    peak = engine.evaluate(
        make_classification_output("screaming", 0.93),
        timestamp=t0 + timedelta(seconds=1),
    )
    assert peak.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}

    quiet_next = engine.evaluate(
        make_classification_output("silence", 0.95, raw_rms=0.001, has_activity=False, is_near_silent=True),
        timestamp=t0 + timedelta(seconds=2),
    )
    # Hysteresis prevents abrupt collapse to NORMAL in a single quiet frame
    assert quiet_next.risk_level != RiskLevel.NORMAL
    assert any("Hysteresis" in r for r in quiet_next.reasons)


def test_high_environmental_noise_attenuates_risk_score() -> None:
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    clean_eng = RiskAssessmentEngine()
    clean_eng.evaluate(make_classification_output("shouting", 0.78, raw_rms=0.12, noise_floor_rms=0.008), t0)
    clean_res = clean_eng.evaluate(
        make_classification_output("agitated_speech", 0.76, raw_rms=0.12, noise_floor_rms=0.008),
        t0 + timedelta(seconds=1),
    )

    noisy_eng = RiskAssessmentEngine()
    noisy_eng.evaluate(make_classification_output("shouting", 0.78, raw_rms=0.14, noise_floor_rms=0.13), t0)
    noisy_res = noisy_eng.evaluate(
        make_classification_output("agitated_speech", 0.76, raw_rms=0.14, noise_floor_rms=0.13),
        t0 + timedelta(seconds=1),
    )

    assert noisy_res.risk_score < clean_res.risk_score
    assert any("ambient noise floor" in r for r in noisy_res.reasons)
