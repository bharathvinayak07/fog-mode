import unittest
from datetime import datetime, timedelta, timezone

from backend.models.domain import (
    CrowdEstimate,
    CrowdLevel,
    CrowdReport,
    DataAvailability,
    DataSource,
    Journey,
    ObservationLookupResult,
    TrainLeg,
    TrainObservation,
)
from backend.models.station import (
    StationConnection,
    StationGraph,
    StationMetadata,
    StationZone,
)


class DomainModelTests(unittest.TestCase):
    def setUp(self):
        self.t0 = datetime(2026, 12, 18, 10, 0, tzinfo=timezone.utc)

    def test_valid_two_leg_journey(self):
        a = TrainLeg("12671", "MAS", "BZA", self.t0, self.t0 + timedelta(hours=6))
        b = TrainLeg("12805", "BZA", "VZM",
                     self.t0 + timedelta(hours=7), self.t0 + timedelta(hours=12))
        journey = Journey("J001", "PSEUDO1", "MAS", "VZM", (a, b), "BZA",
                          created_at=self.t0)
        self.assertEqual(len(journey.legs), 2)

    def test_reject_disconnected_legs(self):
        a = TrainLeg("12671", "MAS", "BZA", self.t0, self.t0 + timedelta(hours=6))
        b = TrainLeg("12805", "MAS", "VZM",
                     self.t0 + timedelta(hours=7), self.t0 + timedelta(hours=12))
        with self.assertRaises(ValueError):
            Journey("J002", "PSEUDO1", "MAS", "VZM", (a, b), "BZA",
                    created_at=self.t0)

    def test_reject_naive_time(self):
        with self.assertRaises(ValueError):
            TrainLeg("12671", "MAS", "BZA", datetime(2026, 12, 18, 10),
                     self.t0 + timedelta(hours=6))

    def test_reject_invalid_event(self):
        with self.assertRaises(ValueError):
            TrainObservation("12671", "BZA", "PASSING", self.t0, self.t0,
                             DataSource.SIMULATED)

    def test_reject_bad_expiry(self):
        with self.assertRaises(ValueError):
            CrowdReport("R1", "MAS", "FOB_A", CrowdLevel.HIGH, self.t0,
                        expires_at=self.t0 - timedelta(minutes=1))

    def test_reject_out_of_range_cci(self):
        with self.assertRaises(ValueError):
            CrowdEstimate("MAS", "FOB_A", 120, CrowdLevel.SEVERE, 0.8, self.t0)

    def test_station_metadata_normalizes_code_and_validates_coordinates(self):
        meta = StationMetadata(
            station_code=" bza ",
            station_name="Vijayawada Junction",
            latitude=16.5186,
            longitude=80.6197,
        )
        self.assertEqual(meta.station_code, "BZA")
        with self.assertRaises(ValueError):
            StationMetadata(station_code="BZA", station_name="Bad", latitude=95.0)
        with self.assertRaises(ValueError):
            StationMetadata(station_code="BZA", station_name="Bad", longitude=190.0)

    def test_station_graph_validates_zone_types_and_edges(self):
        z1 = StationZone("mas", "PLATFORM_1", "PLATFORM", "Platform 1")
        z2 = StationZone("MAS", "EXIT_1", "EXIT", "Main Exit", accessible=True)
        edge = StationConnection("PLATFORM_1", "EXIT_1", 4.5, route_type="WALKWAY")
        graph = StationGraph("MAS", "Chennai Central", (z1, z2), (edge,))
        self.assertTrue(graph.has_layout)
        self.assertEqual(graph.zone_ids, {"PLATFORM_1", "EXIT_1"})

        with self.assertRaises(ValueError):
            StationZone("MAS", "BAD", "INVALID_TYPE", "Bad Zone")
        with self.assertRaises(ValueError):
            StationConnection("PLATFORM_1", "EXIT_1", 0.0)
        with self.assertRaises(ValueError):
            StationGraph("MAS", "Chennai Central", (z1,), (edge,))

    def test_observation_lookup_rejects_inconsistent_availability(self):
        obs = TrainObservation(
            "12671", "BZA", "ARRIVAL", self.t0, self.t0, DataSource.SIMULATED
        )
        with self.assertRaises(ValueError):
            ObservationLookupResult(
                train_number="12671",
                station_code="BZA",
                event_type="ARRIVAL",
                observation=obs,
                availability=DataAvailability.UNAVAILABLE,
            )


if __name__ == "__main__":
    unittest.main()
