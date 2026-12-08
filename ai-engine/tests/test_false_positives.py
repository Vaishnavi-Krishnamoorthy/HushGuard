"""Dedicated false-positive prevention tests for HushGuard safety guarantees."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from hushguard_ai.risk.engine import RiskAssessmentEngine, RiskLevel
from tests.conftest import make_classification_output


@pytest.mark.parametrize(
    "single_event",
    ["shouting", "laughing", "door_slamming", "sharp_impacts", "crying"],
)
def test_single_isolated_event_never_triggers_emergency(single_event: str) -> None:
    """Section 3 invariant: a single shout, laugh, door slam, impact or crying must NOT alert."""
    engine = RiskAssessmentEngine()
    res = engine.evaluate(
        make_classification_output(single_event, 0.96),
        timestamp=datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc),
    )
    assert res.should_alert is False
    assert res.risk_level not in {RiskLevel.HIGH, RiskLevel.CRITICAL}
    if single_event == "laughing":
        assert res.risk_level == RiskLevel.NORMAL
    else:
        assert res.secondary_assessment_required is True


def test_shout_followed_by_laughter_suppresses_false_alarm() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)

    r1 = engine.evaluate(make_classification_output("shouting", 0.85), timestamp=t0)
    assert r1.should_alert is False

    r2 = engine.evaluate(
        make_classification_output("laughing", 0.90),
        timestamp=t0 + timedelta(seconds=1),
    )
    r3 = engine.evaluate(
        make_classification_output("laughing", 0.88),
        timestamp=t0 + timedelta(seconds=2),
    )
    assert r2.should_alert is False
    assert r3.should_alert is False
    assert r3.risk_score < r1.risk_score
    assert any("laughter suppression" in r for r in r2.reasons)


def test_sustained_benign_events_never_trigger_emergency() -> None:
    engine = RiskAssessmentEngine()
    t0 = datetime(2026, 12, 6, 10, 0, 0, tzinfo=timezone.utc)
    benign_seq = [
        ("normal_speech", 0.91),
        ("vehicle_noise", 0.87),
        ("background_noise", 0.85),
        ("laughing", 0.92),
        ("silence", 0.96),
    ]
    for i, (cls, conf) in enumerate(benign_seq):
        res = engine.evaluate(
            make_classification_output(
                cls,
                conf,
                raw_rms=0.001 if cls == "silence" else 0.06,
                has_activity=(cls != "silence"),
                is_near_silent=(cls == "silence"),
            ),
            timestamp=t0 + timedelta(seconds=i),
        )
        assert res.should_alert is False
        assert res.risk_level in {RiskLevel.NORMAL, RiskLevel.LOW}
