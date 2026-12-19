import unittest
from datetime import datetime, timedelta, timezone

from backend.engine.train_prediction import predict_arrival, predict_departure
from backend.models.domain import DataSource, TrainLeg, TrainObservation


class TrainPredictionTests(unittest.TestCase):
    def setUp(self):
        self.leg = TrainLeg(
            train_number="12601",
            origin_code="MAS",
            destination_code="BZA",
            scheduled_departure=datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc),
            scheduled_arrival=datetime(2026, 12, 18, 13, 0, tzinfo=timezone.utc),
        )
        self.now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)

    def test_no_observation_uses_schedule_and_wide_interval(self):
        result = predict_arrival(self.leg, self.now)
        self.assertEqual(result.predicted_time, self.leg.scheduled_arrival)
        self.assertEqual(result.delay_minutes, 0)
        self.assertGreater(result.upper_time, result.predicted_time)
        self.assertEqual(result.confidence, 0.35)

    def test_matching_observation_applies_delay(self):
        observation = TrainObservation(
            train_number="12601", station_code="BZA", event_type="ARRIVAL",
            predicted_time=self.leg.scheduled_arrival + timedelta(minutes=22),
            observed_at=self.now, source=DataSource.SIMULATED,
            delay_minutes=22, confidence=0.8,
        )
        result = predict_arrival(self.leg, self.now, observation)
        self.assertEqual(result.delay_minutes, 22)
        self.assertEqual(result.predicted_time, self.leg.scheduled_arrival + timedelta(minutes=22))
        self.assertEqual(result.confidence, 0.8)

    def test_stale_observation_expands_uncertainty_and_reduces_confidence(self):
        observation = TrainObservation(
            train_number="12601", station_code="BZA", event_type="ARRIVAL",
            predicted_time=self.leg.scheduled_arrival + timedelta(minutes=10),
            observed_at=self.now - timedelta(minutes=45), source=DataSource.SIMULATED,
            delay_minutes=10, confidence=0.8,
        )
        result = predict_arrival(self.leg, self.now, observation)
        self.assertGreater(result.uncertainty_minutes, 5)
        self.assertLess(result.confidence, 0.8)
        self.assertEqual(result.observation_age_minutes, 45)

    def test_wrong_train_observation_is_rejected(self):
        observation = TrainObservation(
            train_number="99999", station_code="BZA", event_type="ARRIVAL",
            predicted_time=self.leg.scheduled_arrival,
            observed_at=self.now, source=DataSource.SIMULATED,
        )
        with self.assertRaises(ValueError):
            predict_arrival(self.leg, self.now, observation)

    def test_departure_uses_origin_station(self):
        result = predict_departure(self.leg, self.now)
        self.assertEqual(result.station_code, "MAS")
        self.assertEqual(result.scheduled_time, self.leg.scheduled_departure)

    def test_naive_current_time_is_rejected(self):
        with self.assertRaises(ValueError):
            predict_arrival(self.leg, datetime(2026, 12, 18, 12, 0))


if __name__ == "__main__":
    unittest.main()
