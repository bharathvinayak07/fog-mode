import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from backend.config import get_settings
from backend.models.domain import CrowdLevel, CrowdReport, DataAvailability
from backend.providers.crowd_memory import InMemoryCrowdReportRepository
from backend.providers.station_json import JsonStationGraphProvider, JsonStationRegistryProvider
from backend.services.crowd_service import (
    CrowdService,
    DuplicateCrowdReportError,
    InvalidCrowdReportError,
    StationLayoutUnknownError,
    StationNotRegisteredError,
    UnknownZoneError,
)


ROOT = Path(__file__).resolve().parents[1]


class CrowdServiceTests(unittest.TestCase):
    def setUp(self):
        settings = get_settings(ROOT)
        self.registry = JsonStationRegistryProvider(settings.station_registry_path)
        self.graph_provider = JsonStationGraphProvider(self.registry, settings.station_graphs_dir)
        self.repo = InMemoryCrowdReportRepository()
        self.service = CrowdService(self.registry, self.graph_provider, self.repo)
        self.now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)

    def test_works_for_multiple_registered_stations(self):
        bza = self.service.submit_report(
            "bza", "CENTRAL_FOB", CrowdLevel.HIGH,
            self.now - timedelta(minutes=1), "session-bza-1234", now=self.now,
        )
        mas = self.service.submit_report(
            "mas", "FOOTBRIDGE_A", CrowdLevel.LOW,
            self.now - timedelta(minutes=1), "session-mas-1234", now=self.now,
        )
        self.assertEqual(bza.estimate_result.station_code, "BZA")
        self.assertEqual(bza.estimate_result.observed_level, "HIGH")
        self.assertEqual(bza.estimate_result.crowd_availability, DataAvailability.REPORTED)

        self.assertEqual(mas.estimate_result.station_code, "MAS")
        self.assertEqual(mas.estimate_result.observed_level, "LOW")
        self.assertEqual(mas.estimate_result.crowd_availability, DataAvailability.REPORTED)

    def test_distinguishes_unknown_from_low(self):
        unknown_res = self.service.estimate_zone("MAS", "PLATFORM_1", now=self.now)
        self.assertEqual(unknown_res.data_status, "NO_RECENT_REPORTS")
        self.assertEqual(unknown_res.crowd_availability, DataAvailability.UNKNOWN)
        self.assertEqual(unknown_res.observed_level, "UNKNOWN")
        self.assertEqual(unknown_res.crowd_estimate.confidence, 0.0)

        self.service.submit_report(
            "MAS", "PLATFORM_1", CrowdLevel.LOW,
            self.now - timedelta(minutes=1), "session-low-1234", now=self.now,
        )
        low_res = self.service.estimate_zone("MAS", "PLATFORM_1", now=self.now)
        self.assertEqual(low_res.data_status, "REPORTS_AVAILABLE")
        self.assertEqual(low_res.crowd_availability, DataAvailability.REPORTED)
        self.assertEqual(low_res.observed_level, "LOW")
        self.assertGreater(low_res.crowd_estimate.confidence, 0.0)

    def test_expired_reports_revert_estimate_to_unknown(self):
        self.service.submit_report(
            "BZA", "PLATFORM_1", CrowdLevel.SEVERE,
            self.now - timedelta(minutes=2), "session-exp-1234", now=self.now,
        )
        after_expiry = self.now + timedelta(minutes=46)
        res = self.service.estimate_zone("BZA", "PLATFORM_1", now=after_expiry)
        self.assertEqual(res.active_report_count, 0)
        self.assertEqual(res.crowd_availability, DataAvailability.UNKNOWN)
        self.assertEqual(res.observed_level, "UNKNOWN")
        self.assertEqual(res.crowd_estimate.confidence, 0.0)

    def test_validation_and_throttling_errors(self):
        with self.assertRaises(StationNotRegisteredError):
            self.service.submit_report("XYZ", "PLATFORM_1", CrowdLevel.HIGH, self.now, "session-12345678", now=self.now)
        with self.assertRaises(StationLayoutUnknownError):
            self.service.submit_report("VZM", "PLATFORM_1", CrowdLevel.HIGH, self.now, "session-12345678", now=self.now)
        with self.assertRaises(UnknownZoneError):
            self.service.submit_report("MAS", "NO_SUCH_ZONE", CrowdLevel.HIGH, self.now, "session-12345678", now=self.now)
        with self.assertRaises(InvalidCrowdReportError):
            self.service.submit_report(
                "MAS", "PLATFORM_1", CrowdLevel.HIGH,
                self.now - timedelta(minutes=15), "session-12345678", now=self.now,
            )
        with self.assertRaises(InvalidCrowdReportError):
            self.service.submit_report(
                "MAS", "PLATFORM_1", CrowdLevel.HIGH,
                self.now + timedelta(minutes=5), "session-12345678", now=self.now,
            )

        self.service.submit_report("BZA", "PLATFORM_1", CrowdLevel.HIGH, self.now, "session-dup-1234", now=self.now)
        with self.assertRaises(DuplicateCrowdReportError):
            self.service.submit_report(
                "BZA", "PLATFORM_1", CrowdLevel.SEVERE,
                self.now + timedelta(seconds=30), "session-dup-1234", now=self.now + timedelta(seconds=30),
            )


if __name__ == "__main__":
    unittest.main()
