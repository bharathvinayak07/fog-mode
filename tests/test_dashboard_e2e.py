import unittest
from datetime import datetime, timezone
from fastapi.testclient import TestClient

from backend.api.app import create_app


class DashboardE2ETests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app())

    def test_dashboard_html_and_static_assets_load(self):
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn("text/html", home.headers.get("content-type", ""))
        self.assertIn("Fog Mode v2", home.text)
        self.assertIn("/static/app.js", home.text)
        self.assertIn("/static/styles.css", home.text)

        js = self.client.get("/static/app.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn("/stations", js.text)
        self.assertIn("/journeys/trains", js.text)
        self.assertIn("/journeys/evaluate", js.text)
        self.assertIn("/crowd/reports", js.text)

        css = self.client.get("/static/styles.css")
        self.assertEqual(css.status_code, 200)

    def test_dashboard_bootstrap_endpoints_return_stations_trains_and_corridors(self):
        stations = self.client.get("/stations")
        self.assertEqual(stations.status_code, 200)
        codes = {s["station_code"] for s in stations.json()["stations"]}
        self.assertEqual(codes, {"MAS", "BZA", "VZM"})

        trains = self.client.get("/journeys/trains", params={"origin_code": "MAS", "destination_code": "BZA"})
        self.assertEqual(trains.status_code, 200)
        self.assertEqual(trains.json()["availability"], "SIMULATED")
        self.assertIn("12671", {t["train_number"] for t in trains.json()["trains"]})

        demo = self.client.get("/demo")
        self.assertEqual(demo.status_code, 200)
        self.assertEqual(len(demo.json()["supported_demo_corridors"]), 3)

    def test_end_to_end_journey_with_step_free_crowd_and_recovery(self):
        now_iso = datetime.now(timezone.utc).isoformat()
        crowd_res = self.client.post(
            "/crowd/reports",
            json={
                "station_code": "BZA",
                "zone_id": "SOUTH_SUBWAY",
                "level": "HIGH",
                "observed_at": now_iso,
                "session_id": "dashboard-e2e-session",
            },
        )
        self.assertEqual(crowd_res.status_code, 201)
        self.assertEqual(crowd_res.json()["observed_level"], "HIGH")

        est_res = self.client.get("/crowd/estimate/BZA/SOUTH_SUBWAY")
        self.assertEqual(est_res.status_code, 200)
        self.assertEqual(est_res.json()["crowd_availability"], "REPORTED")

        eval_res = self.client.post(
            "/journeys/evaluate",
            json={
                "journey_id": "WEB-E2E-1",
                "passenger_ref": "LOCAL-WEB-DEMO",
                "origin_code": "MAS",
                "interchange_code": "BZA",
                "destination_code": "VZM",
                "legs": [
                    {
                        "train_number": "12671",
                        "origin_code": "MAS",
                        "destination_code": "BZA",
                        "scheduled_departure": "2026-12-20T06:00:00+05:30",
                        "scheduled_arrival": "2026-12-20T12:00:00+05:30",
                    },
                    {
                        "train_number": "12805",
                        "origin_code": "BZA",
                        "destination_code": "VZM",
                        "scheduled_departure": "2026-12-20T13:00:00+05:30",
                        "scheduled_arrival": "2026-12-20T18:00:00+05:30",
                    },
                ],
                "evaluated_at": "2026-12-20T11:30:00+05:30",
                "start_platform_zone": "PLATFORM_1",
                "destination_platform_zone": "PLATFORM_5",
                "incoming_arrival_observation": {
                    "train_number": "12671",
                    "station_code": "BZA",
                    "event_type": "ARRIVAL",
                    "predicted_time": "2026-12-20T12:55:00+05:30",
                    "observed_at": "2026-12-20T11:30:00+05:30",
                    "source": "SIMULATED",
                    "delay_minutes": 55,
                    "confidence": 0.85,
                },
                "ticket_context": {"alternative_ticket_status": "UNKNOWN"},
                "step_free_only": True,
                "simulations": 1000,
                "seed": 42,
            },
        )
        self.assertEqual(eval_res.status_code, 200, eval_res.text)
        body = eval_res.json()
        self.assertEqual(body["transfer"]["zones"], ["PLATFORM_1", "SOUTH_SUBWAY", "PLATFORM_5"])
        self.assertEqual(body["state_decision"]["current_status"], "AT_RISK")
        self.assertIsNotNone(body["recovery_plan"])
        option_trains = {item["option"]["train_number"] for item in body["recovery_plan"]["options"]}
        self.assertIn("12807", option_trains)

    def test_unknown_layout_station_dashboard_flow_and_structured_errors(self):
        zones_res = self.client.get("/stations/VZM/zones")
        self.assertEqual(zones_res.status_code, 200)
        self.assertFalse(zones_res.json()["has_layout"])
        self.assertEqual(zones_res.json()["layout_availability"], "UNKNOWN")
        self.assertEqual(zones_res.json()["zones"], [])

        crowd_err = self.client.post(
            "/crowd/reports",
            json={
                "station_code": "VZM",
                "zone_id": "PLATFORM_1",
                "level": "NORMAL",
                "observed_at": datetime.now(timezone.utc).isoformat(),
                "session_id": "dashboard-e2e-vzm",
            },
        )
        self.assertEqual(crowd_err.status_code, 422)
        self.assertEqual(crowd_err.json()["error"]["code"], "STATION_LAYOUT_UNKNOWN")

        not_found = self.client.get("/stations/XYZ/zones")
        self.assertEqual(not_found.status_code, 404)
        self.assertEqual(not_found.json()["error"]["code"], "STATION_NOT_REGISTERED")

        eval_res = self.client.post(
            "/journeys/evaluate",
            json={
                "journey_id": "WEB-E2E-VZM",
                "passenger_ref": "LOCAL-WEB-DEMO",
                "origin_code": "MAS",
                "interchange_code": "VZM",
                "destination_code": "BZA",
                "legs": [
                    {
                        "train_number": "12842",
                        "origin_code": "MAS",
                        "destination_code": "VZM",
                        "scheduled_departure": "2026-12-20T08:00:00+05:30",
                        "scheduled_arrival": "2026-12-20T12:50:00+05:30",
                    },
                    {
                        "train_number": "12742",
                        "origin_code": "VZM",
                        "destination_code": "BZA",
                        "scheduled_departure": "2026-12-20T13:50:00+05:30",
                        "scheduled_arrival": "2026-12-20T19:50:00+05:30",
                    },
                ],
                "evaluated_at": "2026-12-20T11:30:00+05:30",
                "simulations": 1000,
                "seed": 42,
            },
        )
        self.assertEqual(eval_res.status_code, 200, eval_res.text)
        body = eval_res.json()
        self.assertEqual(body["transfer"]["layout_availability"], "UNKNOWN")
        self.assertEqual(body["transfer"]["estimated_transfer_minutes"], 15.0)
        self.assertEqual(body["transfer"]["confidence"], 0.0)
        self.assertLess(body["connection_risk"]["confidence"], 0.25)


if __name__ == "__main__":
    unittest.main()
