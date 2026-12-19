import json
import tempfile
import unittest
from pathlib import Path

from backend.config import get_settings
from backend.models.domain import DataAvailability
from backend.providers.station_json import (
    JsonStationGraphProvider,
    JsonStationRegistryProvider,
    StationProviderError,
)
from backend.services.station_service import shortest_transfer_route


ROOT = Path(__file__).resolve().parents[1]


class StationGraphProviderTests(unittest.TestCase):
    def setUp(self):
        settings = get_settings(ROOT)
        self.registry = JsonStationRegistryProvider(settings.station_registry_path)
        self.provider = JsonStationGraphProvider(self.registry, settings.station_graphs_dir)

    def test_loads_two_structurally_different_station_graphs(self):
        mas_lookup = self.provider.get_graph("MAS")
        bza_lookup = self.provider.get_graph("BZA")

        self.assertTrue(mas_lookup.is_available)
        self.assertTrue(bza_lookup.is_available)
        self.assertEqual(mas_lookup.availability, DataAvailability.SIMULATED)
        self.assertEqual(bza_lookup.availability, DataAvailability.SIMULATED)

        mas_types = {z.zone_type for z in mas_lookup.graph.zones}
        bza_types = {z.zone_type for z in bza_lookup.graph.zones}
        for required_type in {"PLATFORM", "FOOTBRIDGE", "CONCOURSE", "ENTRANCE", "EXIT", "LIFT"}:
            self.assertIn(required_type, mas_types)
            self.assertIn(required_type, bza_types)
        self.assertIn("SUBWAY", bza_types)
        self.assertNotIn("SUBWAY", mas_types)

        mas_route = shortest_transfer_route(mas_lookup.graph, "PLATFORM_1", "PLATFORM_5")
        bza_route = shortest_transfer_route(bza_lookup.graph, "PLATFORM_1", "PLATFORM_5")
        self.assertNotEqual(mas_route["zones"], bza_route["zones"])
        self.assertEqual(mas_route["base_minutes"], 10.0)
        self.assertEqual(bza_route["base_minutes"], 7.5)

    def test_step_free_routing_uses_lift_or_subway_when_requested(self):
        mas_graph = self.provider.get_graph("MAS").graph
        bza_graph = self.provider.get_graph("BZA").graph

        bza_step_free = shortest_transfer_route(
            bza_graph, "PLATFORM_1", "PLATFORM_5", step_free_only=True
        )
        self.assertEqual(bza_step_free["zones"], ["PLATFORM_1", "SOUTH_SUBWAY", "PLATFORM_5"])
        self.assertEqual(bza_step_free["base_minutes"], 8.0)

        with self.assertRaises(ValueError):
            shortest_transfer_route(mas_graph, "PLATFORM_1", "PLATFORM_5", step_free_only=True)

        mas_entrance_to_fob = shortest_transfer_route(
            mas_graph, "ENTRANCE_MAIN", "FOOTBRIDGE_B", step_free_only=True
        )
        self.assertIn("LIFT_CONCOURSE", mas_entrance_to_fob["zones"])

    def test_incomplete_station_returns_explicit_unknown_state(self):
        vzm_lookup = self.provider.get_graph("VZM")
        self.assertFalse(vzm_lookup.is_available)
        self.assertIsNone(vzm_lookup.graph)
        self.assertEqual(vzm_lookup.availability, DataAvailability.UNKNOWN)
        self.assertEqual(self.provider.list_zones("VZM"), [])
        self.assertEqual(self.provider.get_availability("VZM"), DataAvailability.UNKNOWN)

    def test_unregistered_station_is_rejected(self):
        with self.assertRaises(StationProviderError):
            self.provider.get_graph("XYZ")

    def test_mismatched_graph_station_code_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            reg_path = tmp_path / "registry.json"
            reg_path.write_text(
                json.dumps(
                    {
                        "stations": [
                            {
                                "station_code": "BZA",
                                "station_name": "Vijayawada Junction",
                                "layout_availability": "SIMULATED",
                                "graph_file": "bad.json",
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
            (tmp_path / "bad.json").write_text(
                json.dumps(
                    {
                        "station_code": "MAS",
                        "station_name": "Wrong Station",
                        "zones": [{"zone_id": "P1", "zone_type": "PLATFORM", "display_name": "P1"}],
                        "connections": [],
                    }
                ),
                encoding="utf-8",
            )
            registry = JsonStationRegistryProvider(reg_path)
            provider = JsonStationGraphProvider(registry, tmp_path)
            with self.assertRaises(StationProviderError):
                provider.get_graph("BZA")


if __name__ == "__main__":
    unittest.main()
