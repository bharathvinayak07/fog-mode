from __future__ import annotations

from math import isfinite
from typing import Iterable, Union

from backend.models.domain import CrowdEstimate, CrowdLevel, DataAvailability
from backend.models.station import StationGraph
from backend.services.station_service import shortest_transfer_route


CROWD_MULTIPLIER = {
    CrowdLevel.LOW: 1.00,
    CrowdLevel.NORMAL: 1.10,
    CrowdLevel.HIGH: 1.50,
    CrowdLevel.SEVERE: 2.00,
}


def estimate_unknown_layout_transfer(
    station_code: str,
    fallback_minutes: float = 15.0,
    availability: DataAvailability = DataAvailability.UNKNOWN,
    notice: str = "",
) -> dict:
    """Return a conservative fallback transfer estimate when a station layout is UNKNOWN."""
    code = station_code.strip().upper()
    if not code:
        raise ValueError("station_code cannot be empty")
    if not isfinite(fallback_minutes) or fallback_minutes <= 0:
        raise ValueError("fallback_minutes must be finite and positive")

    detail = notice.strip() or f"No verified or simulated station layout is available for {code}."
    return {
        "station_code": code,
        "layout_availability": availability.value,
        "estimation_basis": DataAvailability.ESTIMATED.value,
        "is_verified_route": False,
        "zones": [],
        "base_walk_minutes": None,
        "adjusted_walk_minutes": None,
        "safety_buffer_minutes": 0.0,
        "estimated_transfer_minutes": round(float(fallback_minutes), 2),
        "confidence": 0.0,
        "segments": [],
        "notice": (
            f"Station layout for {code} is {availability.value}. "
            f"Using a conservative {fallback_minutes:.1f}-minute fallback estimate "
            f"(ESTIMATED, not measured or a verified station walking route). {detail}"
        ),
    }


def estimate_crowd_aware_transfer(
    station: Union[dict, StationGraph],
    start_zone: str,
    end_zone: str,
    crowd_estimates: Iterable[CrowdEstimate],
    safety_buffer_minutes: float = 2.0,
    *,
    step_free_only: bool = False,
) -> dict:
    """
    Calculate a route using the station graph, then adjust each traversed
    zone's time using its crowd estimate.

    Edge times are split equally between their endpoint zones as a simple
    prototype assumption. A production station model should store crowd-
    sensitive time on edges/segments directly.
    """
    if safety_buffer_minutes < 0:
        raise ValueError("safety_buffer_minutes cannot be negative")

    station_dict = station.to_dict() if isinstance(station, StationGraph) else station
    layout_availability = str(station_dict.get("availability") or DataAvailability.SIMULATED.value)
    route = shortest_transfer_route(
        station_dict, start_zone, end_zone, step_free_only=step_free_only
    )
    estimates = {
        e.zone_id: e
        for e in crowd_estimates
        if e.station_code == station_dict["station_code"]
    }

    # Build edge lookup honoring step-free preference if requested.
    edges = {}
    for edge in station_dict["connections"]:
        if step_free_only and not edge.get("step_free", True):
            continue
        a, b = edge["from_zone"], edge["to_zone"]
        minutes = float(edge["minutes"])
        edges[(a, b)] = minutes
        if edge.get("bidirectional", True):
            edges[(b, a)] = minutes

    segment_rows = []
    adjusted_walk = 0.0
    confidence_values = []
    for a, b in zip(route["zones"], route["zones"][1:]):
        base = edges[(a, b)]
        endpoint_estimates = [estimates[z] for z in (a, b) if z in estimates]
        usable = [e for e in endpoint_estimates if e.confidence > 0]
        if usable:
            worst = max(usable, key=lambda e: CROWD_MULTIPLIER[e.level])
            multiplier = CROWD_MULTIPLIER[worst.level]
            confidence_values.extend(e.confidence for e in usable)
            crowd_source = worst.level.value
        else:
            multiplier = CROWD_MULTIPLIER[CrowdLevel.NORMAL]
            crowd_source = "UNKNOWN_DEFAULT_NORMAL"

        adjusted = base * multiplier
        adjusted_walk += adjusted
        segment_rows.append({
            "from_zone": a,
            "to_zone": b,
            "base_minutes": base,
            "crowd_multiplier": multiplier,
            "adjusted_minutes": round(adjusted, 2),
            "crowd_basis": crowd_source,
        })

    average_confidence = (
        sum(confidence_values) / len(confidence_values) if confidence_values else 0.0
    )
    is_verified = layout_availability == DataAvailability.VERIFIED.value
    return {
        "station_code": station_dict["station_code"],
        "layout_availability": layout_availability,
        "estimation_basis": "GRAPH_CROWD_ADJUSTED" if confidence_values else DataAvailability.ESTIMATED.value,
        "is_verified_route": is_verified,
        "zones": route["zones"],
        "base_walk_minutes": round(route["base_minutes"], 2),
        "adjusted_walk_minutes": round(adjusted_walk, 2),
        "safety_buffer_minutes": round(safety_buffer_minutes, 2),
        "estimated_transfer_minutes": round(adjusted_walk + safety_buffer_minutes, 2),
        "confidence": round(average_confidence, 2),
        "segments": segment_rows,
        "notice": (
            f"Layout provenance is {layout_availability}; "
            "station graph and crowd multipliers require real-world calibration."
        ),
    }
