import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.config import get_settings
from backend.models.domain import DataAvailability, DataSource, TrainObservation
from backend.providers.observation_stub import (
    CallerSuppliedObservationProvider,
    UnavailableLiveObservationProvider,
)
from backend.providers.timetable_json import JsonTimetableProvider
from backend.services.train_service import TrainDataError


ROOT = Path(__file__).resolve().parents[1]


class TimetableAndObservationProviderTests(unittest.TestCase):
    def setUp(self):
        self.settings = get_settings(ROOT)
        self.timetable = JsonTimetableProvider(self.settings.train_schedules_path)
        self.now = datetime.fromisoformat("2026-12-18T11:30:00+05:30")

    def test_timetable_provider_reports_simulated_provenance_and_finds_corridors(self):
        self.assertEqual(self.timetable.get_availability(), DataAvailability.SIMULATED)
        bza_to_vzm = self.timetable.find_onward_trains(
            "BZA", "VZM", datetime.fromisoformat("2026-12-18T12:30:00+05:30")
        )
        self.assertEqual([t["train_number"] for t in bza_to_vzm], ["12805", "12807"])

        mas_to_bza = self.timetable.find_onward_trains(
            "MAS", "BZA", datetime.fromisoformat("2026-12-18T12:00:00+05:30")
        )
        self.assertEqual([t["train_number"] for t in mas_to_bza], ["12712", "12714"])

        vzm_to_bza = self.timetable.find_onward_trains(
            "VZM", "BZA", datetime.fromisoformat("2026-12-18T13:00:00+05:30")
        )
        self.assertEqual([t["train_number"] for t in vzm_to_bza], ["12742", "12744"])

        self.assertIsNotNone(self.timetable.find_train("12840"))
        self.assertIsNone(self.timetable.find_train("99999"))

    def test_timetable_rejects_same_origin_and_destination(self):
        payload = {
            "trains": [
                {
                    "train_number": "BAD1",
                    "origin_code": "MAS",
                    "destination_code": "MAS",
                    "departure": "2026-12-18T06:00:00+05:30",
                    "arrival": "2026-12-18T09:00:00+05:30",
                    "source": "SIMULATED",
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad_trains.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(TrainDataError):
                JsonTimetableProvider(path)

    def test_unavailable_live_observation_provider_returns_explicit_unavailable(self):
        provider = UnavailableLiveObservationProvider()
        self.assertEqual(provider.get_availability(), DataAvailability.UNAVAILABLE)
        res = provider.get_observation("12671", "BZA", "ARRIVAL", self.now)
        self.assertIsNone(res.observation)
        self.assertEqual(res.availability, DataAvailability.UNAVAILABLE)
        self.assertIsNone(res.source)
        self.assertIn("unavailable", res.notice.lower())

    def test_caller_supplied_observation_provider_uses_match_and_falls_back(self):
        obs = TrainObservation(
            train_number="12671",
            station_code="BZA",
            event_type="ARRIVAL",
            predicted_time=datetime.fromisoformat("2026-12-18T12:25:00+05:30"),
            observed_at=self.now,
            source=DataSource.SIMULATED,
            delay_minutes=25.0,
            confidence=0.85,
        )
        provider = CallerSuppliedObservationProvider([obs])
        hit = provider.get_observation("12671", "bza", "arrival", self.now)
        self.assertEqual(hit.observation, obs)
        self.assertEqual(hit.availability, DataAvailability.SIMULATED)
        self.assertEqual(hit.source, DataSource.SIMULATED)

        miss = provider.get_observation("12805", "BZA", "DEPARTURE", self.now)
        self.assertIsNone(miss.observation)
        self.assertEqual(miss.availability, DataAvailability.UNAVAILABLE)

    def test_observation_provider_rejects_naive_timestamp(self):
        provider = UnavailableLiveObservationProvider()
        with self.assertRaises(ValueError):
            provider.get_observation("12671", "BZA", "ARRIVAL", datetime(2026, 12, 18, 11, 30))


if __name__ == "__main__":
    unittest.main()
