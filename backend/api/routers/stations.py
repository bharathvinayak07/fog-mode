from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.api.dependencies import (
    get_station_graph_provider,
    get_station_registry,
)
from backend.api.errors import FogModeAPIError
from backend.api.serialization import to_jsonable
from backend.providers.interfaces import StationGraphProvider, StationRegistryProvider

router = APIRouter(prefix="/stations", tags=["stations"])


def build_station_zones_payload(
    station_code: str,
    registry: StationRegistryProvider,
    graph_provider: StationGraphProvider,
) -> dict:
    """Shared station-zone payload builder used by both /stations and /crowd zone endpoints."""
    code = station_code.strip().upper()
    station = registry.get_station(code)
    if station is None:
        raise FogModeAPIError(
            404,
            "STATION_NOT_REGISTERED",
            f"Station '{code}' is not registered.",
            context={"station_code": code},
        )

    lookup = graph_provider.get_graph(code)
    if not lookup.is_available or lookup.graph is None:
        return {
            "station_code": code,
            "station_name": station.station_name,
            "layout_availability": lookup.availability.value,
            "has_layout": False,
            "notice": lookup.notice
            or f"Station layout for {code} is {lookup.availability.value}; no zones available.",
            "zones": [],
            "connections_count": 0,
        }

    return {
        "station_code": code,
        "station_name": station.station_name,
        "layout_availability": lookup.availability.value,
        "has_layout": True,
        "notice": lookup.notice or station.data_notice,
        "zones": [to_jsonable(z) for z in lookup.graph.zones],
        "connections_count": len(lookup.graph.connections),
    }


@router.get("")
def list_stations(registry: StationRegistryProvider = Depends(get_station_registry)):
    stations = registry.list_stations()
    return {
        "count": len(stations),
        "data_notice": getattr(registry, "data_notice", ""),
        "stations": [to_jsonable(s) for s in stations],
    }


@router.get("/{station_code}")
def get_station(
    station_code: str,
    registry: StationRegistryProvider = Depends(get_station_registry),
):
    code = station_code.strip().upper()
    station = registry.get_station(code)
    if station is None:
        raise FogModeAPIError(
            404,
            "STATION_NOT_REGISTERED",
            f"Station '{code}' is not registered.",
            context={"station_code": code},
        )
    return to_jsonable(station)


@router.get("/{station_code}/zones")
def list_station_zones(
    station_code: str,
    registry: StationRegistryProvider = Depends(get_station_registry),
    graph_provider: StationGraphProvider = Depends(get_station_graph_provider),
):
    return build_station_zones_payload(station_code, registry, graph_provider)
