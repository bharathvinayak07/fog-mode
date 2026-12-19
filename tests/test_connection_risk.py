import unittest
from datetime import datetime, timedelta, timezone

from backend.engine.connection_risk import classify_risk, estimate_connection_risk
from backend.engine.train_prediction import PredictionResult
from backend.models.domain import RiskLevel


class ConnectionRiskTests(unittest.TestCase):
    def setUp(self):
        base = datetime(2026, 12, 18, 13, 0, tzinfo=timezone.utc)
        self.arrival = PredictionResult(
            train_number="12601", event_type="ARRIVAL", station_code="BZA",
            scheduled_time=base, predicted_time=base,
            lower_time=base-timedelta(minutes=8), upper_time=base+timedelta(minutes=8),
            delay_minutes=0, uncertainty_minutes=4, confidence=0.8,
            observation_age_minutes=2, explanation="test",
        )
        dep = base + timedelta(minutes=45)
        self.departure = PredictionResult(
            train_number="12727", event_type="DEPARTURE", station_code="BZA",
            scheduled_time=dep, predicted_time=dep,
            lower_time=dep-timedelta(minutes=8), upper_time=dep+timedelta(minutes=8),
            delay_minutes=0, uncertainty_minutes=4, confidence=0.9,
            observation_age_minutes=2, explanation="test",
        )

    def test_comfortable_connection_has_low_miss_probability(self):
        result = estimate_connection_risk(self.arrival, self.departure, 10, seed=7)
        self.assertLess(result.miss_probability, 0.10)
        self.assertEqual(result.risk_level, RiskLevel.LOW)

    def test_tight_connection_has_higher_risk_than_comfortable_one(self):
        comfortable = estimate_connection_risk(self.arrival, self.departure, 10, seed=7)
        tight_departure = PredictionResult(**{**self.departure.__dict__,
            "predicted_time": self.arrival.predicted_time + timedelta(minutes=12)})
        tight = estimate_connection_risk(self.arrival, tight_departure, 10, seed=7)
        self.assertGreater(tight.miss_probability, comfortable.miss_probability)

    def test_same_seed_is_reproducible(self):
        a = estimate_connection_risk(self.arrival, self.departure, 20, seed=123)
        b = estimate_connection_risk(self.arrival, self.departure, 20, seed=123)
        self.assertEqual(a.miss_probability, b.miss_probability)

    def test_different_interchange_is_rejected(self):
        other = PredictionResult(**{**self.departure.__dict__, "station_code": "MAS"})
        with self.assertRaises(ValueError):
            estimate_connection_risk(self.arrival, other, 10)

    def test_wrong_event_types_are_rejected(self):
        wrong = PredictionResult(**{**self.arrival.__dict__, "event_type": "DEPARTURE"})
        with self.assertRaises(ValueError):
            estimate_connection_risk(wrong, self.departure, 10)

    def test_invalid_simulation_count_is_rejected(self):
        with self.assertRaises(ValueError):
            estimate_connection_risk(self.arrival, self.departure, 10, simulations=10)

    def test_risk_thresholds(self):
        self.assertEqual(classify_risk(0.05), RiskLevel.LOW)
        self.assertEqual(classify_risk(0.20), RiskLevel.MODERATE)
        self.assertEqual(classify_risk(0.45), RiskLevel.HIGH)
        self.assertEqual(classify_risk(0.80), RiskLevel.CRITICAL)

    def test_unknown_layout_reduces_confidence_without_changing_margin_math(self):
        known = estimate_connection_risk(
            self.arrival, self.departure, 15.0, seed=7,
            layout_available=True, layout_availability="SIMULATED",
        )
        unknown = estimate_connection_risk(
            self.arrival, self.departure, 15.0, seed=7,
            layout_available=False, layout_availability="UNKNOWN",
        )
        self.assertEqual(known.miss_probability, unknown.miss_probability)
        self.assertLess(unknown.confidence, known.confidence)
        self.assertEqual(unknown.layout_availability, "UNKNOWN")
        self.assertIn("UNKNOWN", unknown.explanation)


if __name__ == "__main__":
    unittest.main()
