from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional
from uuid import uuid4

from backend.engine.crowd_intelligence import estimate_crowd, filter_valid_reports
from backend.models.domain import (
    CrowdEstimate,
    CrowdLevel,
    CrowdReport,
    DataAvailability,
    DataSource,
    require_aware,
)
from backend.models.station import StationGraph, StationMetadata
from backend.providers.interfaces import (
    CrowdReportRepository,
    StationGraphProvider,
    StationRegistryProvider,
)


class CrowdServiceError(ValueError):
    """Base error for station-independent crowd operations."""

    error_code = "CROWD_ERROR"


class StationNotRegisteredError(CrowdServiceError):
    error_code = "STATION_NOT_REGISTERED"


class StationLayoutUnknownError(CrowdServiceError):
    error_code = "STATION_LAYOUT_UNKNOWN"


class UnknownZoneError(CrowdServiceError):
    error_code = "UNKNOWN_ZONE"


class InvalidCrowdReportError(CrowdServiceError):
    error_code = "INVALID_CROWD_REPORT"


class DuplicateCrowdReportError(CrowdServiceError):
    error_code = "DUPLICATE_CROWD_REPORT"


@dataclass(frozen=True)
class CrowdZoneEstimateResult:
    station_code: str
    zone_id: str
    crowd_estimate: CrowdEstimate
    active_report_count: int
    data_status: str
    crowd_availability: DataAvailability
    observed_level: str
    notice: str


@dataclass(frozen=True)
class CrowdSubmissionResult:
    report: CrowdReport
    estimate_result: CrowdZoneEstimateResult
    notice: str


class CrowdService:
    """Station-independent service for crowd report validation, throttling, and estimation."""

    def __init__(
        self,
        registry: StationRegistryProvider,
        graph_provider: StationGraphProvider,
        repository: CrowdReportRepository,
        *,
        report_ttl_minutes: int = 45,
        report_max_age_minutes: int = 10,
        report_window_minutes: int = 60,
        duplicate_window_minutes: int = 3,
    ):
        self.registry = registry
        self.graph_provider = graph_provider
        self.repository = repository
        self.report_ttl_minutes = report_ttl_minutes
        self.report_max_age_minutes = report_max_age_minutes
        self.report_window_minutes = report_window_minutes
        self.duplicate_window_minutes = duplicate_window_minutes

    def _require_registered_station(self, station_code: str) -> StationMetadata:
        code = station_code.strip().upper()
        station = self.registry.get_station(code)
        if station is None:
            raise StationNotRegisteredError(f"Station '{code}' is not registered.")
        return station

    def _require_zone(self, station_code: str, zone_id: str) -> StationGraph:
        meta = self._require_registered_station(station_code)
        lookup = self.graph_provider.get_graph(meta.station_code)
        if not lookup.is_available or lookup.graph is None:
            raise StationLayoutUnknownError(
                f"Station '{meta.station_code}' layout is {lookup.availability.value}; "
                "no crowd zones are defined."
            )
        if zone_id not in lookup.graph.zone_ids:
            raise UnknownZoneError(
                f"Unknown zone '{zone_id}' for station {meta.station_code}."
            )
        return lookup.graph

    def submit_report(
        self,
        station_code: str,
        zone_id: str,
        level: CrowdLevel,
        observed_at: datetime,
        session_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> CrowdSubmissionResult:
        require_aware(observed_at, "observed_at")
        eval_now = now or datetime.now(timezone.utc)
        require_aware(eval_now, "now")

        graph = self._require_zone(station_code, zone_id)
        code = graph.station_code

        if observed_at > eval_now + timedelta(minutes=2):
            raise InvalidCrowdReportError("Report time cannot be in the future.")
        if eval_now - observed_at > timedelta(minutes=self.report_max_age_minutes):
            raise InvalidCrowdReportError(
                f"Reports older than {self.report_max_age_minutes} minutes cannot be submitted."
            )

        duplicate_after = eval_now - timedelta(minutes=self.duplicate_window_minutes)
        existing = self.repository.list_reports(code, zone_id)
        duplicate = any(
            r.pseudonymous_session_id == session_id
            and r.observed_at >= duplicate_after
            and (r.expires_at is None or eval_now < r.expires_at)
            for r in existing
        )
        if duplicate:
            raise DuplicateCrowdReportError(
                "You already reported this zone recently. Please wait before submitting again."
            )

        report = CrowdReport(
            report_id=str(uuid4()),
            station_code=code,
            zone_id=zone_id,
            level=level,
            observed_at=observed_at,
            source=DataSource.USER_REPORT,
            expires_at=eval_now + timedelta(minutes=self.report_ttl_minutes),
            pseudonymous_session_id=session_id,
        )
        self.repository.add_report(report)
        estimate_result = self.estimate_zone(code, zone_id, now=eval_now)
        return CrowdSubmissionResult(
            report=report,
            estimate_result=estimate_result,
            notice="Passenger-submitted estimate (REPORTED); confidence depends on independent recent reports.",
        )

    def estimate_zone(
        self,
        station_code: str,
        zone_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> CrowdZoneEstimateResult:
        eval_now = now or datetime.now(timezone.utc)
        require_aware(eval_now, "now")

        graph = self._require_zone(station_code, zone_id)
        code = graph.station_code

        reports = self.repository.list_reports(code, zone_id)
        active = filter_valid_reports(
            reports,
            code,
            zone_id,
            eval_now,
            max_age_minutes=self.report_window_minutes,
        )
        estimate = estimate_crowd(code, zone_id, eval_now, None, active)
        has_reports = bool(active) and estimate.confidence > 0

        return CrowdZoneEstimateResult(
            station_code=code,
            zone_id=zone_id,
            crowd_estimate=estimate,
            active_report_count=len(active),
            data_status="REPORTS_AVAILABLE" if has_reports else "NO_RECENT_REPORTS",
            crowd_availability=(
                DataAvailability.REPORTED if has_reports else DataAvailability.UNKNOWN
            ),
            observed_level=estimate.level.value if has_reports else DataAvailability.UNKNOWN.value,
            notice=(
                "Passenger-submitted estimate (REPORTED); not a sensor or Google Maps feed."
                if has_reports
                else "No recent reports means crowd conditions are UNKNOWN, not LOW."
            ),
        )

    def collect_zone_estimates(
        self,
        station_code: str,
        zone_ids: Iterable[str],
        *,
        now: datetime,
    ) -> list[CrowdEstimate]:
        """Return active crowd estimates for requested zones when layout is available."""
        code = station_code.strip().upper()
        lookup = self.graph_provider.get_graph(code)
        if not lookup.is_available or lookup.graph is None:
            return []

        results: list[CrowdEstimate] = []
        for zone_id in zone_ids:
            if not zone_id or zone_id not in lookup.graph.zone_ids:
                continue
            zone_result = self.estimate_zone(code, zone_id, now=now)
            if zone_result.crowd_estimate.confidence > 0:
                results.append(zone_result.crowd_estimate)
        return results
