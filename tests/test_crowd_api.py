import unittest
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from backend.api.app import create_app


class CrowdAPITests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()
        self.client = TestClient(self.app)

    def report(self, **kw):
        body = {
            "station_code": "BZA",
            "zone_id": "CENTRAL_FOB",
            "level": "HIGH",
            "observed_at": datetime.now(timezone.utc).isoformat(),
            "session_id": "test-session-123",
        }
        body.update(kw)
        return self.client.post("/crowd/reports", json=body)

    def test_zones_endpoints_work_for_multiple_stations_and_unknown_layout(self):
        bza = self.client.get("/crowd/zones/BZA")
        self.assertEqual(bza.status_code, 200)
        self.assertIn("CENTRAL_FOB", [x["zone_id"] for x in bza.json()["zones"]])

        mas = self.client.get("/crowd/zones/MAS")
        self.assertEqual(mas.status_code, 200)
        self.assertIn("FOOTBRIDGE_A", [x["zone_id"] for x in mas.json()["zones"]])

        vzm = self.client.get("/crowd/zones/VZM")
        self.assertEqual(vzm.status_code, 200)
        self.assertEqual(vzm.json()["layout_availability"], "UNKNOWN")
        self.assertEqual(vzm.json()["zones"], [])

        xyz = self.client.get("/crowd/zones/XYZ")
        self.assertEqual(xyz.status_code, 404)
        self.assertEqual(xyz.json()["error"]["code"], "STATION_NOT_REGISTERED")

    def test_report_accepted_with_201_across_registered_stations(self):
        r_bza = self.report(station_code="BZA", zone_id="CENTRAL_FOB", level="HIGH")
        self.assertEqual(r_bza.status_code, 201, r_bza.text)
        self.assertEqual(r_bza.json()["crowd_estimate"]["level"], "HIGH")
        self.assertEqual(r_bza.json()["crowd_availability"], "REPORTED")

        r_mas = self.report(
            station_code="MAS",
            zone_id="FOOTBRIDGE_A",
            level="SEVERE",
            session_id="test-session-mas-123",
        )
        self.assertEqual(r_mas.status_code, 201, r_mas.text)
        self.assertEqual(r_mas.json()["station_code"], "MAS")
        self.assertEqual(r_mas.json()["crowd_estimate"]["level"], "SEVERE")

    def test_invalid_zone_station_unknown_layout_and_old_report_rejected(self):
        self.assertEqual(self.report(zone_id="NO_ZONE").status_code, 422)

        unreg = self.report(station_code="XYZ")
        self.assertEqual(unreg.status_code, 422)
        self.assertEqual(unreg.json()["error"]["code"], "STATION_NOT_REGISTERED")

        unknown_layout = self.report(station_code="VZM", zone_id="PLATFORM_1")
        self.assertEqual(unknown_layout.status_code, 422)
        self.assertEqual(unknown_layout.json()["error"]["code"], "STATION_LAYOUT_UNKNOWN")

        old = self.report(observed_at="2020-01-01T10:00:00+05:30")
        self.assertEqual(old.status_code, 422)

    def test_duplicate_submission_throttled(self):
        self.assertEqual(self.report().status_code, 201)
        dup = self.report()
        self.assertEqual(dup.status_code, 429)
        self.assertEqual(dup.json()["error"]["code"], "DUPLICATE_CROWD_REPORT")

    def test_no_data_is_unknown_not_low_and_low_report_is_reported(self):
        no_data = self.client.get("/crowd/estimate/BZA/PLATFORM_1")
        self.assertEqual(no_data.status_code, 200)
        body = no_data.json()
        self.assertEqual(body["data_status"], "NO_RECENT_REPORTS")
        self.assertEqual(body["crowd_availability"], "UNKNOWN")
        self.assertEqual(body["observed_level"], "UNKNOWN")
        self.assertEqual(body["crowd_estimate"]["confidence"], 0.0)

        self.assertEqual(
            self.report(
                station_code="MAS",
                zone_id="PLATFORM_1",
                level="LOW",
                session_id="test-session-low-123",
            ).status_code,
            201,
        )
        low = self.client.get("/crowd/estimate/MAS/PLATFORM_1")
        self.assertEqual(low.status_code, 200)
        self.assertEqual(low.json()["data_status"], "REPORTS_AVAILABLE")
        self.assertEqual(low.json()["crowd_availability"], "REPORTED")
        self.assertEqual(low.json()["observed_level"], "LOW")

        missing_station = self.client.get("/crowd/estimate/XYZ/PLATFORM_1")
        self.assertEqual(missing_station.status_code, 404)

    def test_expired_report_no_longer_affects_estimate_endpoint(self):
        self.assertEqual(
            self.report(station_code="BZA", zone_id="SOUTH_SUBWAY", level="SEVERE").status_code,
            201,
        )
        # Force expiry on stored report in repository to verify API excludes expired reports.
        repo = self.app.state.container.crowd_repository
        stored = repo._reports[0]
        from dataclasses import replace

        repo._reports[0] = replace(
            stored,
            observed_at=datetime.now(timezone.utc) - timedelta(minutes=50),
            expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        )
        est = self.client.get("/crowd/estimate/BZA/SOUTH_SUBWAY")
        self.assertEqual(est.status_code, 200)
        self.assertEqual(est.json()["active_report_count"], 0)
        self.assertEqual(est.json()["crowd_availability"], "UNKNOWN")

    def test_submitted_crowd_report_influences_journey_evaluation(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        self.assertEqual(
            self.report(
                station_code="MAS",
                zone_id="FOOTBRIDGE_A",
                level="SEVERE",
                observed_at=now_iso,
                session_id="eval-session-1234",
            ).status_code,
            201,
        )
        eval_payload = {
            "journey_id": "API-MAS-CROWD-1",
            "passenger_ref": "LOCAL-DEMO",
            "origin_code": "VZM",
            "interchange_code": "MAS",
            "destination_code": "BZA",
            "legs": [
                {
                    "train_number": "12840",
                    "origin_code": "VZM",
                    "destination_code": "MAS",
                    "scheduled_departure": "2026-12-18T05:30:00+05:30",
                    "scheduled_arrival": "2026-12-18T11:15:00+05:30",
                },
                {
                    "train_number": "12712",
                    "origin_code": "MAS",
                    "destination_code": "BZA",
                    "scheduled_departure": "2026-12-18T12:15:00+05:30",
                    "scheduled_arrival": "2026-12-18T18:15:00+05:30",
                },
            ],
            "evaluated_at": now_iso,
            "start_platform_zone": "PLATFORM_1",
            "destination_platform_zone": "PLATFORM_5",
            "crowd_estimates": [],
            "data_is_fresh": True,
            "simulations": 1000,
            "seed": 7,
        }
        res = self.client.post("/journeys/evaluate", json=eval_payload)
        self.assertEqual(res.status_code, 200, res.text)
        # Note: CrowdReport was submitted at FOOTBRIDGE_A; verify platform report on PLATFORM_1 directly affects segment
        self.assertEqual(
            self.report(
                station_code="MAS",
                zone_id="PLATFORM_1",
                level="SEVERE",
                observed_at=now_iso,
                session_id="eval-session-5678",
            ).status_code,
            201,
        )
        res2 = self.client.post("/journeys/evaluate", json=eval_payload)
        self.assertEqual(res2.status_code, 200, res2.text)
        self.assertGreater(res2.json()["transfer"]["estimated_transfer_minutes"], 13.0)
        self.assertEqual(res2.json()["data_availability"]["crowd"], "REPORTED")


if __name__ == "__main__":
    unittest.main()
