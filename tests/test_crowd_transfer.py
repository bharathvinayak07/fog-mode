import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.models.domain import CrowdEstimate, CrowdLevel, CrowdReport, DataAvailability
from backend.engine.crowd_intelligence import estimate_crowd, freshness_weight
from backend.engine.station_transfer import (
    estimate_crowd_aware_transfer,
    estimate_unknown_layout_transfer,
)
from backend.services.station_service import load_station_data

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)


class CrowdTransferTests(unittest.TestCase):
    def setUp(self):
        self.station = load_station_data(ROOT / "data" / "stations" / "mas_demo.json")
        self.bza_station = load_station_data(ROOT / "data" / "stations" / "bza_demo.json")

    def test_report_freshness_half_life(self):
        report = CrowdReport("R1", "MAS", "FOOTBRIDGE_A", CrowdLevel.HIGH,
                             NOW - timedelta(minutes=20))
        self.assertAlmostEqual(freshness_weight(report, NOW), 0.5, places=5)

    def test_crowd_estimate_combines_baseline_and_reports(self):
        reports = [
            CrowdReport("R1", "MAS", "FOOTBRIDGE_A", CrowdLevel.HIGH, NOW - timedelta(minutes=1)),
            CrowdReport("R2", "MAS", "FOOTBRIDGE_A", CrowdLevel.SEVERE, NOW - timedelta(minutes=2)),
        ]
        estimate = estimate_crowd("MAS", "FOOTBRIDGE_A", NOW, 70, reports)
        self.assertGreater(estimate.cci, 70)
        self.assertGreater(estimate.confidence, 0)

    def test_high_crowd_increases_transfer_time(self):
        estimates = [
            CrowdEstimate("MAS", "FOOTBRIDGE_A", 80, CrowdLevel.SEVERE, 0.8, NOW),
            CrowdEstimate("MAS", "CONCOURSE", 40, CrowdLevel.NORMAL, 0.6, NOW),
            CrowdEstimate("MAS", "FOOTBRIDGE_B", 40, CrowdLevel.NORMAL, 0.6, NOW),
        ]
        result = estimate_crowd_aware_transfer(
            self.station, "PLATFORM_1", "PLATFORM_5", estimates, safety_buffer_minutes=2
        )
        self.assertGreater(result["estimated_transfer_minutes"], result["base_walk_minutes"])
        self.assertEqual(result["base_walk_minutes"], 10.0)

    def test_no_crowd_estimates_uses_conservative_default(self):
        result = estimate_crowd_aware_transfer(
            self.station, "PLATFORM_1", "PLATFORM_5", [], safety_buffer_minutes=2
        )
        self.assertEqual(result["estimated_transfer_minutes"], 13.0)

    def test_transfer_engine_handles_second_station_graph(self):
        estimates = [
            CrowdEstimate("BZA", "CENTRAL_FOB", 85, CrowdLevel.SEVERE, 0.7, NOW),
        ]
        result = estimate_crowd_aware_transfer(
            self.bza_station, "PLATFORM_1", "PLATFORM_5", estimates, safety_buffer_minutes=2
        )
        self.assertEqual(result["station_code"], "BZA")
        self.assertEqual(result["base_walk_minutes"], 7.5)
        self.assertEqual(result["estimated_transfer_minutes"], 17.0)

    def test_unknown_layout_fallback_returns_explicit_estimated_non_verified(self):
        fallback = estimate_unknown_layout_transfer("VZM", fallback_minutes=15.0)
        self.assertEqual(fallback["station_code"], "VZM")
        self.assertEqual(fallback["layout_availability"], DataAvailability.UNKNOWN.value)
        self.assertEqual(fallback["estimation_basis"], DataAvailability.ESTIMATED.value)
        self.assertFalse(fallback["is_verified_route"])
        self.assertEqual(fallback["confidence"], 0.0)
        self.assertEqual(fallback["estimated_transfer_minutes"], 15.0)
        self.assertIn("not measured", fallback["notice"].lower())


if __name__ == "__main__":
    unittest.main()
