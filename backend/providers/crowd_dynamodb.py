from __future__ import annotations

import logging
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Mapping, Optional

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from backend.models.domain import CrowdLevel, CrowdReport, DataSource, require_aware
from backend.providers.interfaces import CrowdReportRepository

logger = logging.getLogger(__name__)


class DynamoDBCrowdRepositoryError(RuntimeError):
    """Raised when DynamoDB crowd-report persistence or deserialization fails."""


class DuplicateCrowdReportWriteError(DynamoDBCrowdRepositoryError):
    """Raised when a conditional write detects an already-persisted report key."""


def build_station_zone(station_code: str, zone_id: str) -> str:
    """Build the DynamoDB partition key `STATION_CODE#ZONE_ID`."""
    code = station_code.strip().upper()
    zone = zone_id.strip()
    if not code or not zone:
        raise ValueError("station_code and zone_id must be non-empty.")
    return f"{code}#{zone}"


def build_report_key(observed_at: datetime, report_id: str) -> str:
    """Build a deterministic, chronologically sortable sort key."""
    require_aware(observed_at, "observed_at")
    rid = report_id.strip()
    if not rid:
        raise ValueError("report_id must be non-empty.")
    utc_stamp = observed_at.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
    return f"{utc_stamp}#{rid}"


def crowd_report_to_item(report: CrowdReport) -> dict[str, Any]:
    """Serialize a CrowdReport domain object to a DynamoDB resource item."""
    require_aware(report.observed_at, "observed_at")
    station_code = report.station_code.strip().upper()
    zone_id = report.zone_id.strip()
    item: dict[str, Any] = {
        "station_zone": build_station_zone(station_code, zone_id),
        "report_key": build_report_key(report.observed_at, report.report_id),
        "report_id": report.report_id,
        "station_code": station_code,
        "zone_id": zone_id,
        "level": report.level.value,
        "observed_at": report.observed_at.isoformat(),
        "source": report.source.value,
    }
    if report.expires_at is not None:
        require_aware(report.expires_at, "expires_at")
        # DynamoDB TTL requires numeric Unix epoch seconds.
        item["expires_at"] = int(report.expires_at.timestamp())
        item["expires_at_iso"] = report.expires_at.isoformat()
    if report.pseudonymous_session_id is not None:
        item["pseudonymous_session_id"] = report.pseudonymous_session_id
    return item


def _parse_aware_iso(raw: Any, field_name: str) -> datetime:
    if not isinstance(raw, str) or not raw.strip():
        raise DynamoDBCrowdRepositoryError(f"Malformed DynamoDB record: invalid '{field_name}'.")
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise DynamoDBCrowdRepositoryError(
            f"Malformed DynamoDB record: unparseable '{field_name}' timestamp."
        ) from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise DynamoDBCrowdRepositoryError(
            f"Malformed DynamoDB record: '{field_name}' must be timezone-aware."
        )
    return dt


def _parse_expires_at(item: Mapping[str, Any]) -> Optional[datetime]:
    raw_epoch = item.get("expires_at")
    raw_iso = item.get("expires_at_iso")
    if raw_epoch is None and raw_iso is None:
        return None
    if raw_epoch is not None:
        if isinstance(raw_epoch, bool) or not isinstance(raw_epoch, (int, float, Decimal)):
            raise DynamoDBCrowdRepositoryError(
                "Malformed DynamoDB record: 'expires_at' must be numeric Unix epoch seconds."
            )
        epoch_dt = datetime.fromtimestamp(int(raw_epoch), tz=timezone.utc)
    else:
        epoch_dt = None

    if raw_iso is not None:
        iso_dt = _parse_aware_iso(raw_iso, "expires_at_iso")
        return iso_dt
    return epoch_dt


def item_to_crowd_report(item: Mapping[str, Any]) -> CrowdReport:
    """Reconstruct a validated CrowdReport from a DynamoDB item."""
    if not isinstance(item, Mapping):
        raise DynamoDBCrowdRepositoryError("Malformed DynamoDB record: expected mapping.")

    required = ("report_id", "station_code", "zone_id", "level", "observed_at", "source")
    for field_name in required:
        if field_name not in item or item[field_name] is None:
            raise DynamoDBCrowdRepositoryError(
                f"Malformed DynamoDB record: missing required field '{field_name}'."
            )

    try:
        level = CrowdLevel(str(item["level"]))
        source = DataSource(str(item["source"]))
        observed_at = _parse_aware_iso(item["observed_at"], "observed_at")
        expires_at = _parse_expires_at(item)
        session_id = item.get("pseudonymous_session_id")
        if session_id is not None and not isinstance(session_id, str):
            raise DynamoDBCrowdRepositoryError(
                "Malformed DynamoDB record: 'pseudonymous_session_id' must be a string."
            )
        return CrowdReport(
            report_id=str(item["report_id"]),
            station_code=str(item["station_code"]).strip().upper(),
            zone_id=str(item["zone_id"]).strip(),
            level=level,
            observed_at=observed_at,
            source=source,
            expires_at=expires_at,
            pseudonymous_session_id=session_id,
        )
    except DynamoDBCrowdRepositoryError:
        raise
    except (TypeError, ValueError) as exc:
        raise DynamoDBCrowdRepositoryError(f"Malformed DynamoDB crowd-report record: {exc}") from exc


class DynamoDBCrowdReportRepository(CrowdReportRepository):
    """
    AWS DynamoDB repository for FogModeCrowdReports.

    Uses `station_zone = STATION_CODE#ZONE_ID` as the partition key and
    `<UTC_ISO8601>#<report_id>` as the sort key, enabling efficient Query access
    per station zone without table Scans. Station-wide queries (zone_id=None)
    are intentionally rejected until a dedicated GSI on `station_code` is added.
    """

    def __init__(
        self,
        table_name: str = "FogModeCrowdReports",
        region_name: str = "ap-southeast-2",
        *,
        table: Optional[Any] = None,
        boto3_session: Optional[boto3.Session] = None,
    ):
        self.table_name = table_name
        self.region_name = region_name
        if table is not None:
            self._table = table
        else:
            session = boto3_session or boto3.Session(region_name=region_name)
            config = Config(
                retries={"max_attempts": 3, "mode": "standard"},
                connect_timeout=5,
                read_timeout=10,
            )
            resource = session.resource("dynamodb", region_name=region_name, config=config)
            self._table = resource.Table(table_name)

    def _conditional_check_exception_type(self) -> Optional[type[BaseException]]:
        meta = getattr(self._table, "meta", None)
        client = getattr(meta, "client", None)
        exceptions = getattr(client, "exceptions", None)
        exc_type = getattr(exceptions, "ConditionalCheckFailedException", None)
        if isinstance(exc_type, type) and issubclass(exc_type, BaseException):
            return exc_type
        return None

    def add_report(self, report: CrowdReport) -> None:
        item = crowd_report_to_item(report)
        condition = Attr("station_zone").not_exists() & Attr("report_key").not_exists()
        cond_exc_type = self._conditional_check_exception_type()

        try:
            self._table.put_item(Item=item, ConditionExpression=condition)
        except Exception as exc:
            if cond_exc_type is not None and isinstance(exc, cond_exc_type):
                logger.warning(
                    "Conditional write conflict for report_id=%s at station_zone=%s",
                    report.report_id,
                    item["station_zone"],
                )
                raise DuplicateCrowdReportWriteError(
                    f"Crowd report '{report.report_id}' already exists in '{self.table_name}'."
                ) from exc
            if isinstance(exc, ClientError):
                error_code = exc.response.get("Error", {}).get("Code", "UnknownClientError")
                if error_code == "ConditionalCheckFailedException":
                    logger.warning(
                        "Conditional write conflict for report_id=%s at station_zone=%s",
                        report.report_id,
                        item["station_zone"],
                    )
                    raise DuplicateCrowdReportWriteError(
                        f"Crowd report '{report.report_id}' already exists in '{self.table_name}'."
                    ) from exc
                logger.error(
                    "DynamoDB put_item failed for table=%s station_zone=%s code=%s",
                    self.table_name,
                    item["station_zone"],
                    error_code,
                )
                raise DynamoDBCrowdRepositoryError(
                    f"DynamoDB put_item failed ({error_code}): {exc}"
                ) from exc
            if isinstance(exc, BotoCoreError):
                logger.error(
                    "AWS SDK error during DynamoDB put_item for table=%s: %s",
                    self.table_name,
                    exc,
                )
                raise DynamoDBCrowdRepositoryError(f"AWS SDK error during put_item: {exc}") from exc
            raise

    def list_reports(
        self,
        station_code: str,
        zone_id: Optional[str] = None,
    ) -> list[CrowdReport]:
        if zone_id is None or not zone_id.strip():
            raise ValueError(
                "zone_id is required for DynamoDB Query on FogModeCrowdReports; "
                "station-wide queries require a GSI on station_code rather than scanning."
            )

        station_zone = build_station_zone(station_code, zone_id)
        reports: list[CrowdReport] = []
        query_kwargs: dict[str, Any] = {
            "KeyConditionExpression": Key("station_zone").eq(station_zone),
            "ScanIndexForward": True,
        }

        try:
            while True:
                response = self._table.query(**query_kwargs)
                for raw_item in response.get("Items", []):
                    reports.append(item_to_crowd_report(raw_item))
                last_key = response.get("LastEvaluatedKey")
                if not last_key:
                    break
                query_kwargs["ExclusiveStartKey"] = last_key
        except DynamoDBCrowdRepositoryError:
            logger.error(
                "Malformed record encountered while querying table=%s station_zone=%s",
                self.table_name,
                station_zone,
            )
            raise
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code", "UnknownClientError")
            logger.error(
                "DynamoDB query failed for table=%s station_zone=%s code=%s",
                self.table_name,
                station_zone,
                error_code,
            )
            raise DynamoDBCrowdRepositoryError(
                f"DynamoDB query failed ({error_code}): {exc}"
            ) from exc
        except BotoCoreError as exc:
            logger.error(
                "AWS SDK error during DynamoDB query for table=%s station_zone=%s: %s",
                self.table_name,
                station_zone,
                exc,
            )
            raise DynamoDBCrowdRepositoryError(f"AWS SDK error during query: {exc}") from exc

        return reports

    def clear(self) -> None:
        raise NotImplementedError(
            "clear() is disabled for DynamoDBCrowdReportRepository to avoid deleting production records."
        )
