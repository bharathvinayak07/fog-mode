import unittest
from fastapi.testclient import TestClient

from backend.api.app import create_app


def bza_payload():
    return {
        "journey_id": "API-DEMO-1",
        "passenger_ref": "LOCAL-DEMO",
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
        "crowd_estimates": [],
        "data_is_fresh": True,
        "simulations": 1000,
        "seed": 7,
    }


def mas_payload():
    return {
        "journey_id": "API-MAS-1",
        "passenger_ref": "LOCAL-DEMO",
        "origin_code": "VZM",
        "interchange_code": "MAS",
        "destination_code": "BZA",
        "legs": [
            {
                "train_number": "12840",
                "origin_code": "VZM",
                "destination_code": "MAS",
                "scheduled_departure": "2026-12-20T05:30:00+05:30",
                "scheduled_arrival": "2026-12-20T11:15:00+05:30",
            },
            {
                "train_number": "12712",
                "origin_code": "MAS",
                "destination_code": "BZA",
                "scheduled_departure": "2026-12-20T12:15:00+05:30",
                "scheduled_arrival": "2026-12-20T18:15:00+05:30",
            },
        ],
        "evaluated_at": "2026-12-20T10:45:00+05:30",
        "start_platform_zone": "PLATFORM_1",
        "destination_platform_zone": "PLATFORM_5",
        "crowd_estimates": [],
        "data_is_fresh": True,
        "simulations": 1000,
        "seed": 7,
    }


def vzm_unknown_payload():
    return {
        "journey_id": "API-VZM-UNKNOWN",
        "passenger_ref": "LOCAL-DEMO",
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
        "crowd_estimates": [],
        "data_is_fresh": True,
        "simulations": 1000,
        "seed": 7,
    }


class APITests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app())

    def test_health(self):
        res = self.client.get("/health")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["registered_stations"], 3)
        self.assertEqual(body["timetable_availability"], "SIMULATED")
        self.assertEqual(body["live_feed_availability"], "UNAVAILABLE")

    def test_demo_preserves_backward_compatibility_and_lists_all_corridors(self):
        res = self.client.get("/demo")
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertEqual(body["origin_code"], "MAS")
        self.assertEqual(body["interchange_code"], "BZA")
        self.assertEqual(body["destination_code"], "VZM")
        self.assertEqual(body["provenance"], "SIMULATED")
        corridors = body["supported_demo_corridors"]
        self.assertEqual(len(corridors), 3)
        self.assertEqual({c["interchange_code"] for c in corridors}, {"BZA", "MAS", "VZM"})
        self.assertTrue(all(c["provenance"] == "SIMULATED" for c in corridors))

    def test_stations_registry_and_zones_endpoints(self):
        listing = self.client.get("/stations")
        self.assertEqual(listing.status_code, 200)
        stations = {s["station_code"]: s for s in listing.json()["stations"]}
        self.assertEqual(set(stations.keys()), {"MAS", "BZA", "VZM"})
        self.assertEqual(stations["BZA"]["station_name"], "Vijayawada Junction")
        self.assertEqual(stations["MAS"]["station_name"], "Chennai Central")
        self.assertEqual(stations["VZM"]["station_name"], "Vizianagaram")

        self.assertEqual(self.client.get("/stations/MAS").status_code, 200)
        missing = self.client.get("/stations/XYZ")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["error"]["code"], "STATION_NOT_REGISTERED")

        bza_zones = self.client.get("/stations/BZA/zones")
        self.assertEqual(bza_zones.status_code, 200)
        self.assertEqual(bza_zones.json()["layout_availability"], "SIMULATED")
        self.assertIn("SOUTH_SUBWAY", [z["zone_id"] for z in bza_zones.json()["zones"]])

        vzm_zones = self.client.get("/stations/VZM/zones")
        self.assertEqual(vzm_zones.status_code, 200)
        self.assertEqual(vzm_zones.json()["layout_availability"], "UNKNOWN")
        self.assertEqual(vzm_zones.json()["zones"], [])

        xyz_zones = self.client.get("/stations/XYZ/zones")
        self.assertEqual(xyz_zones.status_code, 404)
        self.assertEqual(xyz_zones.json()["error"]["code"], "STATION_NOT_REGISTERED")

    def test_evaluation_works_across_multiple_interchanges_and_unknown_layout(self):
        r_bza = self.client.post("/journeys/evaluate", json=bza_payload())
        self.assertEqual(r_bza.status_code, 200, r_bza.text)
        self.assertEqual(r_bza.json()["transfer"]["station_code"], "BZA")
        self.assertEqual(r_bza.json()["transfer"]["base_walk_minutes"], 7.5)
        self.assertIn("heuristic", r_bza.json()["data_notice"])

        r_mas = self.client.post("/journeys/evaluate", json=mas_payload())
        self.assertEqual(r_mas.status_code, 200, r_mas.text)
        self.assertEqual(r_mas.json()["transfer"]["station_code"], "MAS")
        self.assertEqual(r_mas.json()["transfer"]["base_walk_minutes"], 10.0)
        self.assertNotEqual(r_bza.json()["transfer"]["zones"], r_mas.json()["transfer"]["zones"])

        r_vzm = self.client.post("/journeys/evaluate", json=vzm_unknown_payload())
        self.assertEqual(r_vzm.status_code, 200, r_vzm.text)
        vzm_body = r_vzm.json()
        self.assertEqual(vzm_body["transfer"]["layout_availability"], "UNKNOWN")
        self.assertEqual(vzm_body["transfer"]["estimation_basis"], "ESTIMATED")
        self.assertFalse(vzm_body["transfer"]["is_verified_route"])
        self.assertEqual(vzm_body["transfer"]["confidence"], 0.0)
        self.assertEqual(vzm_body["transfer"]["estimated_transfer_minutes"], 15.0)
        self.assertLess(
            vzm_body["connection_risk"]["confidence"],
            r_bza.json()["connection_risk"]["confidence"],
        )
        self.assertTrue(any("UNKNOWN" in w for w in vzm_body["warnings"]))

    def test_timezone_required(self):
        p = bza_payload()
        p["evaluated_at"] = "2026-12-20T11:30:00"
        res = self.client.post("/journeys/evaluate", json=p)
        self.assertEqual(res.status_code, 422)
        self.assertEqual(res.json()["error"]["code"], "VALIDATION_ERROR")

    def test_exactly_two_legs(self):
        p = bza_payload()
        p["legs"] = p["legs"][:1]
        self.assertEqual(self.client.post("/journeys/evaluate", json=p).status_code, 422)

    def test_unregistered_interchange_rejected_with_structured_422(self):
        p = bza_payload()
        p["interchange_code"] = "XYZ"
        p["legs"][0]["destination_code"] = "XYZ"
        p["legs"][1]["origin_code"] = "XYZ"
        r = self.client.post("/journeys/evaluate", json=p)
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["code"], "STATION_NOT_REGISTERED")

    def test_invalid_zone_for_known_interchange_rejected(self):
        p = bza_payload()
        p["destination_platform_zone"] = "NO_SUCH_ZONE"
        r = self.client.post("/journeys/evaluate", json=p)
        self.assertEqual(r.status_code, 422)
        self.assertEqual(r.json()["error"]["code"], "JOURNEY_EVALUATION_ERROR")

    def test_invalid_crowd_score(self):
        p = bza_payload()
        p["crowd_estimates"] = [
            {
                "station_code": "BZA",
                "zone_id": "PLATFORM_1",
                "cci": 140,
                "level": "SEVERE",
                "confidence": 0.8,
                "estimated_at": "2026-12-20T11:25:00+05:30",
            }
        ]
        self.assertEqual(self.client.post("/journeys/evaluate", json=p).status_code, 422)


if __name__ == "__main__":
    unittest.main()
