"""Automated tests for the temporal risk assessment engine."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from hushguard_ai.risk.engine import RiskAssessmentEngine, RiskLevel
from tests.conftest import make_classification_output


def test_separate_screaming_episodes_escalate_after_observed_cessation() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    first = engine.evaluate(make_classification_output("screaming", 0.90), timestamp=t0)
    assert first.should_alert is False
    assert first.secondary_assessment_required is True
    assert first.risk_level == RiskLevel.ELEVATED

    quiet = engine.evaluate(
        make_classification_output(
            "silence", 0.95, raw_rms=0.001, has_activity=False, is_near_silent=True
        ),
        timestamp=t0 + timedelta(seconds=4),
        evidence_start=t0 + timedelta(seconds=2),
        evidence_end=t0 + timedelta(seconds=4),
    )
    assert quiet.should_alert is False

    second = engine.evaluate(
        make_classification_output("screaming", 0.92),
        timestamp=t0 + timedelta(seconds=6),
        evidence_start=t0 + timedelta(seconds=4),
        evidence_end=t0 + timedelta(seconds=6),
    )
    assert second.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}
    assert second.should_alert is True
    assert second.pipeline_stage == "ALERT"
    assert any("multiple independent episodes" in r for r in second.reasons)


def test_dangerous_event_combinations_escalate_with_independent_evidence() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    r1 = engine.evaluate(make_classification_output("glass_breaking", 0.88), timestamp=t0)
    assert r1.should_alert is False

    engine.evaluate(
        make_classification_output(
            "silence", 0.95, raw_rms=0.001, has_activity=False, is_near_silent=True
        ),
        timestamp=t0 + timedelta(seconds=4),
        evidence_start=t0 + timedelta(seconds=2),
        evidence_end=t0 + timedelta(seconds=4),
    )

    r2 = engine.evaluate(
        make_classification_output("screaming", 0.89),
        timestamp=t0 + timedelta(seconds=6),
        evidence_start=t0 + timedelta(seconds=4),
        evidence_end=t0 + timedelta(seconds=6),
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

    engine.evaluate(
        make_classification_output("screaming", 0.91),
        timestamp=t0 + timedelta(seconds=2),
        evidence_start=t0,
        evidence_end=t0 + timedelta(seconds=2),
    )
    engine.evaluate(
        make_classification_output(
            "silence", 0.95, raw_rms=0.001, has_activity=False, is_near_silent=True
        ),
        timestamp=t0 + timedelta(seconds=4),
        evidence_start=t0 + timedelta(seconds=2),
        evidence_end=t0 + timedelta(seconds=4),
    )
    peak = engine.evaluate(
        make_classification_output("screaming", 0.93),
        timestamp=t0 + timedelta(seconds=6),
        evidence_start=t0 + timedelta(seconds=4),
        evidence_end=t0 + timedelta(seconds=6),
    )
    assert peak.risk_level in {RiskLevel.HIGH, RiskLevel.CRITICAL}

    quiet_next = engine.evaluate(
        make_classification_output(
            "silence", 0.95, raw_rms=0.001, has_activity=False, is_near_silent=True
        ),
        timestamp=t0 + timedelta(seconds=8),
        evidence_start=t0 + timedelta(seconds=6),
        evidence_end=t0 + timedelta(seconds=8),
    )
    assert quiet_next.risk_level != RiskLevel.NORMAL
    assert any("Hysteresis" in r for r in quiet_next.reasons)


def test_high_environmental_noise_attenuates_risk_score() -> None:
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    clean_eng = RiskAssessmentEngine()
    clean_eng.evaluate(
        make_classification_output("shouting", 0.78, raw_rms=0.12, noise_floor_rms=0.008), t0
    )
    clean_res = clean_eng.evaluate(
        make_classification_output("agitated_speech", 0.76, raw_rms=0.12, noise_floor_rms=0.008),
        t0 + timedelta(seconds=2),
    )

    noisy_eng = RiskAssessmentEngine()
    noisy_eng.evaluate(
        make_classification_output("shouting", 0.78, raw_rms=0.14, noise_floor_rms=0.13), t0
    )
    noisy_res = noisy_eng.evaluate(
        make_classification_output("agitated_speech", 0.76, raw_rms=0.14, noise_floor_rms=0.13),
        t0 + timedelta(seconds=2),
    )

    assert noisy_res.risk_score < clean_res.risk_score
    assert any("ambient noise floor" in r for r in noisy_res.reasons)


@pytest.mark.parametrize("event", ["screaming", "sharp_impacts", "glass_breaking"])
def test_overlapping_windows_of_one_event_do_not_confirm_multiple_events(event: str) -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    results = []
    for hop in range(4):
        start = t0 + timedelta(seconds=hop * 0.5)
        end = start + timedelta(seconds=2)
        results.append(
            engine.evaluate(
                make_classification_output(event, 0.96),
                timestamp=end,
                evidence_start=start,
                evidence_end=end,
            )
        )

    assert all(result.should_alert is False for result in results)
    assert all(result.risk_level not in {RiskLevel.HIGH, RiskLevel.CRITICAL} for result in results)


def test_adjacent_non_overlapping_screaming_windows_remain_one_event() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    results = [
        engine.evaluate(
            make_classification_output("screaming", 0.96),
            timestamp=t0 + timedelta(seconds=2 * i + 2),
            evidence_start=t0 + timedelta(seconds=2 * i),
            evidence_end=t0 + timedelta(seconds=2 * i + 2),
        )
        for i in range(3)
    ]

    assert all(result.should_alert is False for result in results)
    assert len(engine._independent_distress_events(list(engine._history))) == 1


def test_continuous_sharp_impacts_remain_one_event_across_adjacent_windows() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    results = [
        engine.evaluate(
            make_classification_output("sharp_impacts", 0.97),
            timestamp=t0 + timedelta(seconds=2 * i + 2),
            evidence_start=t0 + timedelta(seconds=2 * i),
            evidence_end=t0 + timedelta(seconds=2 * i + 2),
        )
        for i in range(3)
    ]

    assert all(result.should_alert is False for result in results)
    assert len(engine._independent_distress_events(list(engine._history))) == 1


def test_distress_class_changes_without_quiet_boundary_remain_one_episode() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    results = []
    for index, event in enumerate(("screaming", "sharp_impacts", "glass_breaking")):
        start = t0 + timedelta(seconds=2 * index)
        end = start + timedelta(seconds=2)
        results.append(
            engine.evaluate(
                make_classification_output(event, 0.97),
                timestamp=end,
                evidence_start=start,
                evidence_end=end,
            )
        )

    assert all(result.should_alert is False for result in results)
    assert len(engine._independent_distress_events(list(engine._history))) == 1


def test_silence_interval_and_new_onset_create_a_distinct_episode() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    first = engine.evaluate(
        make_classification_output("screaming", 0.92),
        timestamp=t0 + timedelta(seconds=2),
        evidence_start=t0,
        evidence_end=t0 + timedelta(seconds=2),
    )
    engine.evaluate(
        make_classification_output(
            "silence", 0.98, raw_rms=0.001, has_activity=False, is_near_silent=True
        ),
        timestamp=t0 + timedelta(seconds=4),
        evidence_start=t0 + timedelta(seconds=2),
        evidence_end=t0 + timedelta(seconds=4),
    )
    second = engine.evaluate(
        make_classification_output("screaming", 0.94),
        timestamp=t0 + timedelta(seconds=6),
        evidence_start=t0 + timedelta(seconds=4),
        evidence_end=t0 + timedelta(seconds=6),
    )

    assert first.should_alert is False
    assert second.should_alert is True
    assert len(engine._independent_distress_events(list(engine._history))) == 2


def test_distress_window_overlapping_cessation_cannot_start_new_episode() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    engine.evaluate(
        make_classification_output("screaming", 0.92),
        timestamp=t0 + timedelta(seconds=2),
        evidence_start=t0,
        evidence_end=t0 + timedelta(seconds=2),
    )
    engine.evaluate(
        make_classification_output(
            "silence", 0.98, raw_rms=0.001, has_activity=False, is_near_silent=True
        ),
        timestamp=t0 + timedelta(seconds=4),
        evidence_start=t0 + timedelta(seconds=2),
        evidence_end=t0 + timedelta(seconds=4),
    )
    overlap = engine.evaluate(
        make_classification_output("screaming", 0.97),
        timestamp=t0 + timedelta(seconds=5, milliseconds=500),
        evidence_start=t0 + timedelta(seconds=3, milliseconds=500),
        evidence_end=t0 + timedelta(seconds=5, milliseconds=500),
    )

    assert overlap.should_alert is False
    assert len(engine._independent_distress_events(list(engine._history))) == 1


def test_future_timestamp_is_rejected_without_poisoning_risk_history() -> None:
    engine = RiskAssessmentEngine()
    future = datetime.now(timezone.utc) + timedelta(minutes=5)

    with pytest.raises(ValueError, match="future"):
        engine.evaluate(make_classification_output("screaming", 0.95), timestamp=future)

    assert len(engine._history) == 0
