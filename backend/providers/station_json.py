from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from backend.models.domain import DataAvailability
from backend.models.station import StationGraph, StationGraphLookup, StationMetadata, StationZone
from backend.providers.interfaces import StationGraphProvider, StationRegistryProvider
from backend.services.station_service import StationDataError, build_station_graph


class StationProviderError(ValueError):
    """Raised when station registry or graph configuration is invalid."""


def _parse_availability(raw: object, default: DataAvailability) -> DataAvailability:
    if raw is None:
        return default
    try:
        return DataAvailability(str(raw).strip().upper())
    except ValueError as exc:
        raise StationProviderError(f"Unsupported availability status '{raw}'.") from exc


class JsonStationRegistryProvider(StationRegistryProvider):
    """Loads registered railway stations and availability flags from a JSON registry."""

    def __init__(self, registry_path: str | Path):
        self.registry_path = Path(registry_path)
        self._stations, self.data_notice = self._load_registry(self.registry_path)

    @staticmethod
    def _load_registry(path: Path) -> tuple[dict[str, StationMetadata], str]:
        with path.open("r", encoding="utf-8") as file:
            payload = json.load(file)
        if not isinstance(payload, dict) or not isinstance(payload.get("stations"), list):
            raise StationProviderError("Station registry JSON must contain a 'stations' list.")

        notice = str(payload.get("data_notice") or "")
        stations: dict[str, StationMetadata] = {}
        for item in payload["stations"]:
            try:
                meta = StationMetadata(
                    station_code=item["station_code"],
                    station_name=item["station_name"],
                    latitude=item.get("latitude"),
                    longitude=item.get("longitude"),
                    railway_zone=item.get("railway_zone"),
                    city=item.get("city"),
                    state=item.get("state"),
                    layout_availability=_parse_availability(
                        item.get("layout_availability"), DataAvailability.UNKNOWN
                    ),
                    timetable_availability=_parse_availability(
                        item.get("timetable_availability"), DataAvailability.UNKNOWN
                    ),
                    live_feed_availability=_parse_availability(
                        item.get("live_feed_availability"), DataAvailability.UNAVAILABLE
                    ),
                    crowd_availability=_parse_availability(
                        item.get("crowd_availability"), DataAvailability.UNKNOWN
                    ),
                    data_notice=str(item.get("data_notice") or ""),
                    graph_file=item.get("graph_file"),
                    metadata=dict(item.get("metadata") or {}),
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise StationProviderError(f"Invalid station registry entry: {exc}") from exc

            if meta.station_code in stations:
                raise StationProviderError(f"Duplicate station_code '{meta.station_code}' in registry.")
            stations[meta.station_code] = meta

        return stations, notice

    def list_stations(self) -> list[StationMetadata]:
        return list(self._stations.values())

    def get_station(self, station_code: str) -> Optional[StationMetadata]:
        return self._stations.get(station_code.strip().upper())


class JsonStationGraphProvider(StationGraphProvider):
    """Loads station-specific transfer graphs from JSON files using the Station Registry."""

    def __init__(
        self,
        registry: StationRegistryProvider,
        graphs_dir: str | Path,
    ):
        self.registry = registry
        self.graphs_dir = Path(graphs_dir)
        self._cache: dict[str, StationGraph] = {}

    def get_graph(self, station_code: str) -> StationGraphLookup:
        code = station_code.strip().upper()
        meta = self.registry.get_station(code)
        if meta is None:
            raise StationProviderError(f"Station '{code}' is not registered.")

        if meta.layout_availability in {DataAvailability.UNKNOWN, DataAvailability.UNAVAILABLE}:
            return StationGraphLookup(
                station_code=code,
                graph=None,
                availability=meta.layout_availability,
                notice=meta.data_notice
                or f"Station layout for {code} is {meta.layout_availability.value}.",
            )

        if code in self._cache:
            cached = self._cache[code]
            return StationGraphLookup(
                station_code=code,
                graph=cached,
                availability=cached.availability,
                notice=cached.data_notice or meta.data_notice,
            )

        if not meta.graph_file:
            return StationGraphLookup(
                station_code=code,
                graph=None,
                availability=DataAvailability.UNKNOWN,
                notice=f"No station graph file configured for {code}; layout is UNKNOWN.",
            )

        graph_path = self.graphs_dir / meta.graph_file
        if not graph_path.exists():
            return StationGraphLookup(
                station_code=code,
                graph=None,
                availability=DataAvailability.UNAVAILABLE,
                notice=f"Configured graph file for {code} is unavailable.",
            )

        with graph_path.open("r", encoding="utf-8") as file:
            raw = json.load(file)
        try:
            graph = build_station_graph(raw)
        except StationDataError as exc:
            raise StationProviderError(f"Invalid station graph for {code}: {exc}") from exc

        if graph.station_code != code:
            raise StationProviderError(
                f"Graph file {meta.graph_file} declares station_code '{graph.station_code}', expected '{code}'."
            )

        self._cache[code] = graph
        return StationGraphLookup(
            station_code=code,
            graph=graph,
            availability=graph.availability,
            notice=graph.data_notice or meta.data_notice,
        )

    def list_zones(self, station_code: str) -> list[StationZone]:
        lookup = self.get_graph(station_code)
        if not lookup.is_available or lookup.graph is None:
            return []
        return list(lookup.graph.zones)

    def get_availability(self, station_code: str) -> DataAvailability:
        return self.get_graph(station_code).availability
