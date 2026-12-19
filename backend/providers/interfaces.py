from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional

from backend.models.domain import CrowdReport, DataAvailability, ObservationLookupResult
from backend.models.station import StationGraphLookup, StationMetadata, StationZone


class StationRegistryProvider(ABC):
    """Interface for discovering registered railway stations and their data availability."""

    @abstractmethod
    def list_stations(self) -> list[StationMetadata]:
        """Return metadata for all registered stations."""

    @abstractmethod
    def get_station(self, station_code: str) -> Optional[StationMetadata]:
        """Return metadata for one station code, or None if not registered."""

    def station_exists(self, station_code: str) -> bool:
        return self.get_station(station_code) is not None


class StationGraphProvider(ABC):
    """Interface for loading station-specific zones and transfer graphs."""

    @abstractmethod
    def get_graph(self, station_code: str) -> StationGraphLookup:
        """Return station graph or explicit UNKNOWN/UNAVAILABLE lookup state."""

    @abstractmethod
    def list_zones(self, station_code: str) -> list[StationZone]:
        """Return known navigable zones for a station (empty if layout is UNKNOWN)."""

    @abstractmethod
    def get_availability(self, station_code: str) -> DataAvailability:
        """Return layout data availability for a station."""


class TimetableProvider(ABC):
    """Interface for scheduled train services (separated from live running status)."""

    @abstractmethod
    def list_trains(
        self,
        origin_code: Optional[str] = None,
        destination_code: Optional[str] = None,
    ) -> list[dict]:
        """Return scheduled train records, optionally filtered by corridor."""

    @abstractmethod
    def find_onward_trains(
        self,
        station_code: str,
        destination_code: str,
        after: datetime,
        limit: int = 5,
    ) -> list[dict]:
        """Find scheduled onward direct trains departing after a timezone-aware time."""

    @abstractmethod
    def find_train(self, train_number: str) -> Optional[dict]:
        """Lookup a scheduled train by train number."""

    @abstractmethod
    def get_availability(self) -> DataAvailability:
        """Return availability classification for the timetable source."""


class LiveObservationProvider(ABC):
    """Interface for live or simulated train running observations."""

    @abstractmethod
    def get_observation(
        self,
        train_number: str,
        station_code: str,
        event_type: str,
        at_time: datetime,
    ) -> ObservationLookupResult:
        """Look up an operational observation or return UNAVAILABLE/UNKNOWN."""

    @abstractmethod
    def get_availability(self) -> DataAvailability:
        """Return availability classification for the observation provider."""


class CrowdReportRepository(ABC):
    """Interface for storing and querying passenger-submitted crowd reports."""

    @abstractmethod
    def add_report(self, report: CrowdReport) -> None:
        """Persist a validated crowd report."""

    @abstractmethod
    def list_reports(
        self,
        station_code: str,
        zone_id: Optional[str] = None,
    ) -> list[CrowdReport]:
        """Return stored crowd reports filtered by station and optional zone."""

    @abstractmethod
    def clear(self) -> None:
        """Remove stored reports (intended for test isolation)."""
