import unittest
from pathlib import Path
from datetime import datetime
from backend.services.train_service import load_train_schedules, find_onward_trains
from backend.services.station_service import load_station_data, shortest_transfer_route

ROOT = Path(__file__).resolve().parents[1]


class ServiceTests(unittest.TestCase):
    def test_load_demo_trains_and_find_onward(self):
        trains = load_train_schedules(ROOT / "data" / "train_schedules_demo.json")
        after = datetime.fromisoformat("2026-12-18T12:30:00+05:30")
        found = find_onward_trains(trains, "BZA", "VZM", after)
        self.assertEqual([t["train_number"] for t in found], ["12805", "12807"])

    def test_train_search_rejects_naive_time(self):
        trains = load_train_schedules(ROOT / "data" / "train_schedules_demo.json")
        with self.assertRaises(ValueError):
            find_onward_trains(trains, "BZA", "VZM", datetime(2026, 12, 18, 12))

    def test_shortest_station_route(self):
        station = load_station_data(ROOT / "data" / "stations" / "mas_demo.json")
        route = shortest_transfer_route(station, "PLATFORM_1", "PLATFORM_5")
        self.assertEqual(route["zones"], ["PLATFORM_1", "FOOTBRIDGE_A", "CONCOURSE", "FOOTBRIDGE_B", "PLATFORM_5"])
        self.assertEqual(route["base_minutes"], 10.0)

    def test_unknown_zone_rejected(self):
        station = load_station_data(ROOT / "data" / "stations" / "mas_demo.json")
        with self.assertRaises(ValueError):
            shortest_transfer_route(station, "PLATFORM_1", "PLATFORM_99")


if __name__ == "__main__":
    unittest.main()
