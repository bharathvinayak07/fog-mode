import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from unittest.mock import MagicMock, patch

from botocore.exceptions import BotoCoreError, ClientError

from backend.api.dependencies import create_container
from backend.config import get_settings
from backend.models.domain import CrowdLevel, CrowdReport, DataSource
from backend.providers.crowd_dynamodb import (
    DynamoDBCrowdReportRepository,
    DynamoDBCrowdRepositoryError,
    DuplicateCrowdReportWriteError,
    build_report_key,
    build_station_zone,
    crowd_report_to_item,
    item_to_crowd_report,
)
from backend.providers.crowd_memory import InMemoryCrowdReportRepository
from backend.providers.station_json import JsonStationGraphProvider, JsonStationRegistryProvider
from backend.services.crowd_service import CrowdService


ROOT = Path(__file__).resolve().parents[1]


class FakeConditionalCheckFailedException(ClientError):
    pass


class FakeDynamoDBTable:
    """Minimal in-memory mock of a boto3 DynamoDB Table supporting put_item and query."""

    def __init__(self):
        self.items: dict[tuple[str, str], dict] = {}
        self.put_calls: list[dict] = []
        self.query_calls: list[dict] = []
        self.scan_called = False

        exceptions = MagicMock()
        exceptions.ConditionalCheckFailedException = FakeConditionalCheckFailedException
        client = MagicMock()
        client.exceptions = exceptions
        meta = MagicMock()
        meta.client = client
        self.meta = meta

    def put_item(self, **kwargs):
        self.put_calls.append(kwargs)
        item = dict(kwargs["Item"])
        key = (item["station_zone"], item["report_key"])
        if "ConditionExpression" in kwargs and key in self.items:
            raise FakeConditionalCheckFailedException(
                {"Error": {"Code": "ConditionalCheckFailedException", "Message": "Conditional request failed"}},
                "PutItem",
            )
        self.items[key] = item
        return {"ResponseMetadata": {"HTTPStatusCode": 200}}

    def query(self, **kwargs):
        self.query_calls.append(kwargs)
        # Extract equality value from boto3 Key("station_zone").eq(...) condition expression.
        expr = kwargs["KeyConditionExpression"]
        pk_value = expr.get_expression()["values"][1]
        matching = [
            dict(v)
            for (pk, _sk), v in sorted(self.items.items())
            if pk == pk_value
        ]
        return {"Items": matching}

    def scan(self, **_kwargs):
        self.scan_called = True
        raise AssertionError("Scan must not be called by DynamoDBCrowdReportRepository")


class CrowdDynamoDBTests(unittest.TestCase):
    def setUp(self):
        self.t0 = datetime(2026, 12, 19, 10, 15, 30, 123456, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        self.expires = self.t0 + timedelta(minutes=45)
        self.report = CrowdReport(
            report_id="rep-001",
            station_code="bza",
            zone_id="CENTRAL_FOB",
            level=CrowdLevel.HIGH,
            observed_at=self.t0,
            source=DataSource.USER_REPORT,
            expires_at=self.expires,
            pseudonymous_session_id="sess-xyz-123",
        )

    def test_key_generation_and_roundtrip_serialization(self):
        pk = build_station_zone("bza", "CENTRAL_FOB")
        self.assertEqual(pk, "BZA#CENTRAL_FOB")

        sk1 = build_report_key(self.t0, "rep-001")
        sk2 = build_report_key(self.t0, "rep-001")
        self.assertEqual(sk1, sk2)
        self.assertTrue(sk1.endswith("#rep-001"))
        self.assertEqual(sk1, "2026-12-19T04:45:30.123456Z#rep-001")

        item = crowd_report_to_item(self.report)
        self.assertEqual(item["station_zone"], "BZA#CENTRAL_FOB")
        self.assertEqual(item["report_key"], sk1)
        self.assertEqual(item["level"], "HIGH")
        self.assertEqual(item["source"], "USER_REPORT")
        self.assertEqual(item["observed_at"], self.t0.isoformat())
        self.assertIsInstance(item["expires_at"], int)
        self.assertEqual(item["expires_at"], int(self.expires.timestamp()))
        self.assertEqual(item["pseudonymous_session_id"], "sess-xyz-123")

        reconstructed = item_to_crowd_report(item)
        self.assertEqual(reconstructed.report_id, "rep-001")
        self.assertEqual(reconstructed.station_code, "BZA")
        self.assertEqual(reconstructed.zone_id, "CENTRAL_FOB")
        self.assertEqual(reconstructed.level, CrowdLevel.HIGH)
        self.assertEqual(reconstructed.source, DataSource.USER_REPORT)
        self.assertEqual(reconstructed.observed_at, self.t0)
        self.assertEqual(reconstructed.expires_at, self.expires)
        self.assertEqual(reconstructed.pseudonymous_session_id, "sess-xyz-123")

    def test_deserializes_numeric_decimal_ttl_without_iso_helper(self):
        item = {
            "station_zone": "MAS#FOOTBRIDGE_A",
            "report_key": "2026-12-19T04:45:30.000000Z#rep-002",
            "report_id": "rep-002",
            "station_code": "MAS",
            "zone_id": "FOOTBRIDGE_A",
            "level": "SEVERE",
            "observed_at": "2026-12-19T04:45:30+00:00",
            "source": "USER_REPORT",
            "expires_at": Decimal(str(int(self.expires.timestamp()))),
        }
        reconstructed = item_to_crowd_report(item)
        self.assertEqual(reconstructed.level, CrowdLevel.SEVERE)
        self.assertIsNotNone(reconstructed.expires_at)
        self.assertEqual(int(reconstructed.expires_at.timestamp()), int(self.expires.timestamp()))
        self.assertEqual(reconstructed.expires_at.tzinfo, timezone.utc)

    def test_optional_fields_omitted_and_reconstructed_as_none(self):
        minimal = CrowdReport(
            report_id="rep-min",
            station_code="MAS",
            zone_id="PLATFORM_1",
            level=CrowdLevel.LOW,
            observed_at=self.t0,
        )
        item = crowd_report_to_item(minimal)
        self.assertNotIn("expires_at", item)
        self.assertNotIn("expires_at_iso", item)
        self.assertNotIn("pseudonymous_session_id", item)

        reconstructed = item_to_crowd_report(item)
        self.assertIsNone(reconstructed.expires_at)
        self.assertIsNone(reconstructed.pseudonymous_session_id)

    def test_malformed_record_raises_explicit_error(self):
        bad_missing = {
            "report_id": "rep-bad",
            "station_code": "BZA",
            "zone_id": "PLATFORM_1",
            "level": "HIGH",
            "observed_at": self.t0.isoformat(),
        }
        with self.assertRaises(DynamoDBCrowdRepositoryError):
            item_to_crowd_report(bad_missing)

        bad_enum = {
            "report_id": "rep-bad-enum",
            "station_code": "BZA",
            "zone_id": "PLATFORM_1",
            "level": "EXTREME",
            "observed_at": self.t0.isoformat(),
            "source": "USER_REPORT",
        }
        with self.assertRaises(DynamoDBCrowdRepositoryError):
            item_to_crowd_report(bad_enum)

        bad_naive = {
            "report_id": "rep-naive",
            "station_code": "BZA",
            "zone_id": "PLATFORM_1",
            "level": "HIGH",
            "observed_at": "2026-12-19T10:15:30",
            "source": "USER_REPORT",
        }
        with self.assertRaises(DynamoDBCrowdRepositoryError):
            item_to_crowd_report(bad_naive)

        bad_ttl = {
            "report_id": "rep-bad-ttl",
            "station_code": "BZA",
            "zone_id": "PLATFORM_1",
            "level": "HIGH",
            "observed_at": self.t0.isoformat(),
            "source": "USER_REPORT",
            "expires_at": True,
        }
        with self.assertRaises(DynamoDBCrowdRepositoryError):
            item_to_crowd_report(bad_ttl)

    def test_put_query_empty_results_and_pagination(self):
        table = FakeDynamoDBTable()
        repo = DynamoDBCrowdReportRepository(table=table)

        self.assertEqual(repo.list_reports("BZA", "CENTRAL_FOB"), [])
        self.assertFalse(table.scan_called)

        repo.add_report(self.report)
        self.assertEqual(len(table.put_calls), 1)
        self.assertIn("ConditionExpression", table.put_calls[0])

        results = repo.list_reports("bza", "CENTRAL_FOB")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].report_id, "rep-001")
        self.assertEqual(len(table.query_calls), 2)
        self.assertFalse(table.scan_called)

        # Verify pagination across LastEvaluatedKey pages using a mock table.
        paged_table = MagicMock()
        item1 = crowd_report_to_item(self.report)
        report2 = CrowdReport(
            report_id="rep-002",
            station_code="BZA",
            zone_id="CENTRAL_FOB",
            level=CrowdLevel.SEVERE,
            observed_at=self.t0 + timedelta(minutes=1),
        )
        item2 = crowd_report_to_item(report2)
        paged_table.query.side_effect = [
            {"Items": [item1], "LastEvaluatedKey": {"station_zone": "BZA#CENTRAL_FOB", "report_key": item1["report_key"]}},
            {"Items": [item2]},
        ]
        paged_repo = DynamoDBCrowdReportRepository(table=paged_table)
        all_items = paged_repo.list_reports("BZA", "CENTRAL_FOB")
        self.assertEqual([r.report_id for r in all_items], ["rep-001", "rep-002"])
        self.assertEqual(paged_table.query.call_count, 2)

    def test_station_wide_query_without_zone_is_rejected_without_scanning(self):
        table = FakeDynamoDBTable()
        repo = DynamoDBCrowdReportRepository(table=table)
        with self.assertRaises(ValueError):
            repo.list_reports("BZA")
        self.assertFalse(table.scan_called)

    def test_conditional_write_conflict_raises_duplicate_error(self):
        table = FakeDynamoDBTable()
        repo = DynamoDBCrowdReportRepository(table=table)
        repo.add_report(self.report)
        with self.assertRaises(DuplicateCrowdReportWriteError):
            repo.add_report(self.report)

    def test_aws_service_errors_are_wrapped_explicitly(self):
        table = MagicMock()
        table.put_item.side_effect = ClientError(
            {"Error": {"Code": "ProvisionedThroughputExceededException", "Message": "Throttled"}},
            "PutItem",
        )
        table.query.side_effect = BotoCoreError()
        repo = DynamoDBCrowdReportRepository(table=table)

        with self.assertRaises(DynamoDBCrowdRepositoryError):
            repo.add_report(self.report)
        with self.assertRaises(DynamoDBCrowdRepositoryError):
            repo.list_reports("BZA", "CENTRAL_FOB")

    def test_clear_refuses_to_delete_production_data(self):
        table = FakeDynamoDBTable()
        repo = DynamoDBCrowdReportRepository(table=table)
        repo.add_report(self.report)
        with self.assertRaises(NotImplementedError):
            repo.clear()
        self.assertEqual(len(repo.list_reports("BZA", "CENTRAL_FOB")), 1)

    def test_provider_selection_via_configuration(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("FOG_MODE_STORAGE_BACKEND", None)
            default_cfg = get_settings(ROOT)
            self.assertEqual(default_cfg.storage_backend, "memory")
            self.assertEqual(default_cfg.aws_region, "ap-southeast-2")
            self.assertEqual(default_cfg.crowd_table_name, "FogModeCrowdReports")
            default_container = create_container(default_cfg)
            self.assertIsInstance(default_container.crowd_repository, InMemoryCrowdReportRepository)

        with patch.dict(
            os.environ,
            {
                "FOG_MODE_STORAGE_BACKEND": "dynamodb",
                "AWS_REGION": "ap-southeast-2",
                "FOG_MODE_CROWD_TABLE": "FogModeCrowdReports",
            },
        ):
            dynamo_cfg = get_settings(ROOT)
            self.assertEqual(dynamo_cfg.storage_backend, "dynamodb")
            fake_session = MagicMock()
            fake_resource = MagicMock()
            fake_resource.Table.return_value = FakeDynamoDBTable()
            fake_session.resource.return_value = fake_resource
            with patch("boto3.Session", return_value=fake_session):
                dynamo_container = create_container(dynamo_cfg)
            self.assertIsInstance(dynamo_container.crowd_repository, DynamoDBCrowdReportRepository)
            self.assertEqual(dynamo_container.crowd_repository.table_name, "FogModeCrowdReports")
            self.assertEqual(dynamo_container.crowd_repository.region_name, "ap-southeast-2")

        with patch.dict(os.environ, {"FOG_MODE_STORAGE_BACKEND": "invalid"}):
            with self.assertRaises(ValueError):
                get_settings(ROOT)

    def test_memory_mode_does_not_import_boto3(self):
        script = (
            "import sys; "
            "from backend.api.dependencies import create_container; "
            "create_container(); "
            "assert 'boto3' not in sys.modules, 'boto3 should not be imported in memory mode'"
        )
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_crowd_service_works_with_dynamodb_repository(self):
        settings = get_settings(ROOT)
        registry = JsonStationRegistryProvider(settings.station_registry_path)
        graph_provider = JsonStationGraphProvider(registry, settings.station_graphs_dir)
        repo = DynamoDBCrowdReportRepository(table=FakeDynamoDBTable())
        service = CrowdService(registry, graph_provider, repo)

        now = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
        sub = service.submit_report(
            "MAS",
            "FOOTBRIDGE_A",
            CrowdLevel.HIGH,
            now - timedelta(minutes=1),
            "session-ddb-test-1",
            now=now,
        )
        self.assertEqual(sub.estimate_result.station_code, "MAS")
        self.assertEqual(sub.estimate_result.active_report_count, 1)
        self.assertEqual(sub.estimate_result.observed_level, "HIGH")


if __name__ == "__main__":
    unittest.main()
