import json
import tempfile
import unittest
from pathlib import Path

from backend.config import get_settings
from backend.models.domain import DataAvailability
from backend.providers.station_json import JsonStationRegistryProvider, StationProviderError


ROOT = Path(__file__).resolve().parents[1]


class StationRegistryTests(unittest.TestCase):
    def setUp(self):
        self.settings = get_settings(ROOT)
        self.registry = JsonStationRegistryProvider(self.settings.station_registry_path)

    def test_loads_registered_stations_with_corrected_names_and_coordinates(self):
        stations = {s.station_code: s for s in self.registry.list_stations()}
        self.assertEqual(set(stations.keys()), {"MAS", "BZA", "VZM"})

        self.assertEqual(stations["MAS"].station_name, "Chennai Central")
        self.assertAlmostEqual(stations["MAS"].latitude, 13.0827, places=4)
        self.assertEqual(stations["MAS"].layout_availability, DataAvailability.SIMULATED)
        self.assertEqual(stations["MAS"].live_feed_availability, DataAvailability.UNAVAILABLE)

        self.assertEqual(stations["BZA"].station_name, "Vijayawada Junction")
        self.assertAlmostEqual(stations["BZA"].latitude, 16.5186, places=4)
        self.assertEqual(stations["BZA"].layout_availability, DataAvailability.SIMULATED)

        self.assertEqual(stations["VZM"].station_name, "Vizianagaram")
        self.assertEqual(stations["VZM"].layout_availability, DataAvailability.UNKNOWN)
        self.assertEqual(stations["VZM"].crowd_availability, DataAvailability.UNKNOWN)

    def test_station_lookup_is_case_insensitive_and_handles_unknown_codes(self):
        self.assertTrue(self.registry.station_exists("bza"))
        self.assertEqual(self.registry.get_station("mas").station_name, "Chennai Central")
        self.assertFalse(self.registry.station_exists("XYZ"))
        self.assertIsNone(self.registry.get_station("XYZ"))

    def test_rejects_duplicate_station_codes(self):
        payload = {
            "stations": [
                {"station_code": "MAS", "station_name": "Chennai Central"},
                {"station_code": "mas", "station_name": "Duplicate"},
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "dup_registry.json"
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(StationProviderError):
                JsonStationRegistryProvider(path)


if __name__ == "__main__":
    unittest.main()
