from __future__ import annotations

from threading import Lock
from typing import Optional

from backend.models.domain import CrowdReport
from backend.providers.interfaces import CrowdReportRepository


class InMemoryCrowdReportRepository(CrowdReportRepository):
    """Thread-safe in-memory repository for development and local testing."""

    def __init__(self):
        self._lock = Lock()
        self._reports: list[CrowdReport] = []

    def add_report(self, report: CrowdReport) -> None:
        with self._lock:
            self._reports.append(report)

    def list_reports(
        self,
        station_code: str,
        zone_id: Optional[str] = None,
    ) -> list[CrowdReport]:
        code = station_code.strip().upper()
        with self._lock:
            return [
                r
                for r in self._reports
                if r.station_code == code and (zone_id is None or r.zone_id == zone_id)
            ]

    def clear(self) -> None:
        with self._lock:
            self._reports.clear()
