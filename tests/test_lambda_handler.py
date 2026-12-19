import os
import json
import unittest
from unittest.mock import patch

from backend.config import get_settings
from backend.lambda_handler import configure_lambda_environment, handler


def _apigw_v2_event(method: str, path: str, body: dict | None = None) -> dict:
    headers = {}
    raw_body = None
    if body is not None:
        headers["content-type"] = "application/json"
        raw_body = json.dumps(body)

    return {
        "version": "2.0",
        "routeKey": f"{method} {path}",
        "rawPath": path,
        "rawQueryString": "",
        "headers": headers,
        "requestContext": {
            "accountId": "191228416939",
            "apiId": "local-smoke",
            "domainName": "example.execute-api.ap-southeast-2.amazonaws.com",
            "domainPrefix": "example",
            "http": {
                "method": method,
                "path": path,
                "protocol": "HTTP/1.1",
                "sourceIp": "127.0.0.1",
                "userAgent": "unittest",
            },
            "requestId": "smoke-req-1",
            "routeKey": f"{method} {path}",
            "stage": "$default",
            "time": "19/Dec/2026:15:00:00 +0000",
            "timeEpoch": 1797692400000,
        },
        "body": raw_body,
        "isBase64Encoded": False,
    }


class LambdaHandlerSmokeTests(unittest.TestCase):
    def test_lambda_handler_serves_health_dashboard_static_and_stations(self):
        health_resp = handler(_apigw_v2_event("GET", "/health"), None)
        self.assertEqual(health_resp["statusCode"], 200)
        health_body = json.loads(health_resp["body"])
        self.assertEqual(health_body["status"], "ok")
        self.assertEqual(health_body["registered_stations"], 3)

        dash_resp = handler(_apigw_v2_event("GET", "/"), None)
        self.assertEqual(dash_resp["statusCode"], 200)
        self.assertIn("Fog Mode v2", dash_resp["body"])

        js_resp = handler(_apigw_v2_event("GET", "/static/app.js"), None)
        self.assertEqual(js_resp["statusCode"], 200)
        self.assertIn("/stations", js_resp["body"])

        stations_resp = handler(_apigw_v2_event("GET", "/stations"), None)
        self.assertEqual(stations_resp["statusCode"], 200)
        codes = {s["station_code"] for s in json.loads(stations_resp["body"])["stations"]}
        self.assertEqual(codes, {"MAS", "BZA", "VZM"})

    def test_lambda_handler_evaluates_journey_end_to_end(self):
        payload = {
            "journey_id": "LAMBDA-SMOKE-1",
            "passenger_ref": "SMOKE-TEST",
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
            "simulations": 500,
            "seed": 7,
        }
        resp = handler(_apigw_v2_event("POST", "/journeys/evaluate", payload), None)
        self.assertEqual(resp["statusCode"], 200, resp.get("body"))
        body = json.loads(resp["body"])
        self.assertEqual(body["transfer"]["station_code"], "BZA")
        self.assertIn("connection_risk", body)

    def test_lambda_environment_defaults_and_preserves_explicit_overrides(self):
        with patch.dict(os.environ, {"AWS_LAMBDA_FUNCTION_NAME": "fog-mode-api"}, clear=True):
            configure_lambda_environment()
            cfg = get_settings()
            self.assertEqual(cfg.storage_backend, "dynamodb")
            self.assertEqual(cfg.aws_region, "ap-southeast-2")
            self.assertEqual(cfg.crowd_table_name, "FogModeCrowdReports")

        with patch.dict(
            os.environ,
            {
                "AWS_LAMBDA_FUNCTION_NAME": "fog-mode-api",
                "FOG_MODE_STORAGE_BACKEND": "memory",
                "AWS_REGION": "ap-southeast-2",
                "FOG_MODE_CROWD_TABLE": "CustomTable",
            },
            clear=True,
        ):
            configure_lambda_environment()
            cfg = get_settings()
            self.assertEqual(cfg.storage_backend, "memory")
            self.assertEqual(cfg.crowd_table_name, "CustomTable")


if __name__ == "__main__":
    unittest.main()
