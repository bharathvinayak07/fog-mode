from __future__ import annotations

import heapq
import json
from pathlib import Path
from typing import Union

from backend.models.domain import DataAvailability
from backend.models.station import StationConnection, StationGraph, StationZone


class StationDataError(ValueError):
    pass


def _parse_availability(raw: object, default: DataAvailability) -> DataAvailability:
    if raw is None:
        return default
    try:
        return DataAvailability(str(raw).strip().upper())
    except ValueError as exc:
        raise StationDataError(f"Unsupported availability status '{raw}'.") from exc


def build_station_graph(payload: dict) -> StationGraph:
    """Validate and construct a typed StationGraph from a parsed JSON dictionary."""
    if not isinstance(payload, dict):
        raise StationDataError("Station payload must be a JSON object.")
    if "station_code" not in payload or "zones" not in payload or "connections" not in payload:
        raise StationDataError("Station data needs station_code, zones and connections.")

    station_code = str(payload["station_code"]).strip().upper()
    station_name = str(payload.get("station_name") or station_code)
    graph_availability = _parse_availability(
        payload.get("availability"), DataAvailability.SIMULATED
    )
    data_notice = str(payload.get("data_notice") or "")

    try:
        zones = tuple(
            StationZone(
                station_code=station_code,
                zone_id=z["zone_id"],
                zone_type=z["zone_type"],
                display_name=z.get("display_name") or z["zone_id"],
                accessible=bool(z.get("accessible", True)),
                floor_level=z.get("floor_level"),
                availability=_parse_availability(
                    z.get("availability"), graph_availability
                ),
            )
            for z in payload["zones"]
        )
        connections = tuple(
            StationConnection(
                from_zone=c["from_zone"],
                to_zone=c["to_zone"],
                minutes=float(c["minutes"]),
                bidirectional=bool(c.get("bidirectional", True)),
                route_type=c.get("route_type", "WALKWAY"),
                step_free=bool(c.get("step_free", True)),
                availability=_parse_availability(
                    c.get("availability"), graph_availability
                ),
            )
            for c in payload["connections"]
        )
        return StationGraph(
            station_code=station_code,
            station_name=station_name,
            zones=zones,
            connections=connections,
            availability=graph_availability,
            data_notice=data_notice,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise StationDataError(str(exc)) from exc


def load_station_data(path: str | Path) -> dict:
    """Load and validate a station graph JSON file into the standard dict representation."""
    with Path(path).open("r", encoding="utf-8") as file:
        raw = json.load(file)
    return build_station_graph(raw).to_dict()


def shortest_transfer_route(
    station: Union[dict, StationGraph],
    start_zone: str,
    end_zone: str,
    *,
    step_free_only: bool = False,
) -> dict:
    """Find the minimum-time route between zones using Dijkstra's algorithm."""
    station_dict = station.to_dict() if isinstance(station, StationGraph) else station
    zones_by_id = {z["zone_id"]: z for z in station_dict["zones"]}
    if start_zone not in zones_by_id or end_zone not in zones_by_id:
        raise ValueError("Start or end zone does not exist in this station.")
    if step_free_only and (
        not zones_by_id[start_zone].get("accessible", True)
        or not zones_by_id[end_zone].get("accessible", True)
    ):
        raise ValueError("Start or end zone is not marked accessible for step-free routing.")
    if start_zone == end_zone:
        return {"zones": [start_zone], "base_minutes": 0.0, "step_free_only": step_free_only}

    adjacency: dict[str, list[tuple[str, float]]] = {zone_id: [] for zone_id in zones_by_id}
    for edge in station_dict["connections"]:
        if step_free_only and not edge.get("step_free", True):
            continue
        from_z = edge["from_zone"]
        to_z = edge["to_zone"]
        minutes = float(edge["minutes"])
        if not step_free_only or zones_by_id[to_z].get("accessible", True):
            adjacency[from_z].append((to_z, minutes))
        if edge.get("bidirectional", True) and (
            not step_free_only or zones_by_id[from_z].get("accessible", True)
        ):
            adjacency[to_z].append((from_z, minutes))

    queue = [(0.0, start_zone, [start_zone])]
    best = {start_zone: 0.0}

    while queue:
        distance, current, path = heapq.heappop(queue)
        if distance > best.get(current, float("inf")):
            continue
        if current == end_zone:
            return {
                "zones": path,
                "base_minutes": round(distance, 2),
                "step_free_only": step_free_only,
            }
        for neighbor, minutes in adjacency[current]:
            candidate = distance + minutes
            if candidate < best.get(neighbor, float("inf")):
                best[neighbor] = candidate
                heapq.heappush(queue, (candidate, neighbor, path + [neighbor]))

    raise ValueError(f"No transfer route exists from {start_zone} to {end_zone}.")
