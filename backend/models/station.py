from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from math import isfinite
from typing import Any, Optional

from backend.models.domain import DataAvailability


class ZoneType(str, Enum):
    PLATFORM = "PLATFORM"
    FOOTBRIDGE = "FOOTBRIDGE"
    CONCOURSE = "CONCOURSE"
    ENTRANCE = "ENTRANCE"
    EXIT = "EXIT"
    LIFT = "LIFT"
    SUBWAY = "SUBWAY"
    OTHER = "OTHER"


class RouteType(str, Enum):
    WALKWAY = "WALKWAY"
    FOOTBRIDGE = "FOOTBRIDGE"
    STAIRS = "STAIRS"
    LIFT = "LIFT"
    RAMP = "RAMP"
    SUBWAY = "SUBWAY"
    ESCALATOR = "ESCALATOR"
    OTHER = "OTHER"


VALID_ZONE_TYPES = {z.value for z in ZoneType}
VALID_ROUTE_TYPES = {r.value for r in RouteType}


@dataclass(frozen=True)
class StationMetadata:
    """Registered railway station metadata and per-domain data availability."""

    station_code: str
    station_name: str
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    railway_zone: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    layout_availability: DataAvailability = DataAvailability.UNKNOWN
    timetable_availability: DataAvailability = DataAvailability.UNKNOWN
    live_feed_availability: DataAvailability = DataAvailability.UNAVAILABLE
    crowd_availability: DataAvailability = DataAvailability.UNKNOWN
    data_notice: str = ""
    graph_file: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        code = self.station_code.strip().upper()
        if not code:
            raise ValueError("station_code cannot be empty")
        object.__setattr__(self, "station_code", code)
        if not self.station_name.strip():
            raise ValueError("station_name cannot be empty")
        if self.latitude is not None and (not isfinite(self.latitude) or not -90 <= self.latitude <= 90):
            raise ValueError("latitude must be between -90 and 90")
        if self.longitude is not None and (not isfinite(self.longitude) or not -180 <= self.longitude <= 180):
            raise ValueError("longitude must be between -180 and 180")


@dataclass(frozen=True)
class StationZone:
    """Navigable station zone (platform, footbridge, entrance, exit, lift, etc.)."""

    station_code: str
    zone_id: str
    zone_type: str
    display_name: str
    accessible: bool = True
    floor_level: Optional[str] = None
    availability: DataAvailability = DataAvailability.SIMULATED

    def __post_init__(self):
        code = self.station_code.strip().upper()
        zid = self.zone_id.strip()
        ztype = str(self.zone_type).strip().upper()
        if not code:
            raise ValueError("station_code cannot be empty")
        if not zid:
            raise ValueError("zone_id cannot be empty")
        if ztype not in VALID_ZONE_TYPES:
            raise ValueError(f"Unsupported zone_type '{self.zone_type}'")
        if not self.display_name.strip():
            raise ValueError("display_name cannot be empty")
        object.__setattr__(self, "station_code", code)
        object.__setattr__(self, "zone_id", zid)
        object.__setattr__(self, "zone_type", ztype)


@dataclass(frozen=True)
class StationConnection:
    """Walking or vertical-transfer edge connecting two zones in a station."""

    from_zone: str
    to_zone: str
    minutes: float
    bidirectional: bool = True
    route_type: str = RouteType.WALKWAY.value
    step_free: bool = True
    availability: DataAvailability = DataAvailability.SIMULATED

    def __post_init__(self):
        if not self.from_zone.strip() or not self.to_zone.strip():
            raise ValueError("Connection endpoints cannot be empty")
        if self.from_zone == self.to_zone:
            raise ValueError("Connection endpoints must differ")
        if not isfinite(self.minutes) or self.minutes <= 0:
            raise ValueError("Connection time must be positive")
        rtype = str(self.route_type).strip().upper()
        if rtype not in VALID_ROUTE_TYPES:
            raise ValueError(f"Unsupported route_type '{self.route_type}'")
        object.__setattr__(self, "route_type", rtype)


@dataclass(frozen=True)
class StationGraph:
    """Typed station transfer graph with explicit availability and provenance."""

    station_code: str
    station_name: str
    zones: tuple[StationZone, ...]
    connections: tuple[StationConnection, ...]
    availability: DataAvailability = DataAvailability.SIMULATED
    data_notice: str = ""

    def __post_init__(self):
        code = self.station_code.strip().upper()
        if not code:
            raise ValueError("station_code cannot be empty")
        object.__setattr__(self, "station_code", code)
        zone_ids = set()
        for zone in self.zones:
            if zone.station_code != code:
                raise ValueError(f"Zone {zone.zone_id} belongs to {zone.station_code}, expected {code}")
            if zone.zone_id in zone_ids:
                raise ValueError(f"Duplicate zone_id '{zone.zone_id}' in station {code}")
            zone_ids.add(zone.zone_id)
        for edge in self.connections:
            if edge.from_zone not in zone_ids or edge.to_zone not in zone_ids:
                raise ValueError(f"Connection ({edge.from_zone} -> {edge.to_zone}) references an unknown zone")

    @property
    def zone_ids(self) -> set[str]:
        return {z.zone_id for z in self.zones}

    @property
    def has_layout(self) -> bool:
        return bool(self.zones) and self.availability not in {
            DataAvailability.UNKNOWN,
            DataAvailability.UNAVAILABLE,
        }

    def get_zone(self, zone_id: str) -> Optional[StationZone]:
        return next((z for z in self.zones if z.zone_id == zone_id), None)

    def to_dict(self) -> dict[str, Any]:
        """Serialize to the dictionary shape consumed by transfer/routing helpers."""
        return {
            "station_code": self.station_code,
            "station_name": self.station_name,
            "availability": self.availability.value,
            "data_notice": self.data_notice,
            "zones": [
                {
                    "zone_id": z.zone_id,
                    "zone_type": z.zone_type,
                    "display_name": z.display_name,
                    "accessible": z.accessible,
                    "floor_level": z.floor_level,
                    "availability": z.availability.value,
                }
                for z in self.zones
            ],
            "connections": [
                {
                    "from_zone": c.from_zone,
                    "to_zone": c.to_zone,
                    "minutes": c.minutes,
                    "bidirectional": c.bidirectional,
                    "route_type": c.route_type,
                    "step_free": c.step_free,
                    "availability": c.availability.value,
                }
                for c in self.connections
            ],
        }


@dataclass(frozen=True)
class StationGraphLookup:
    """Explicit lookup wrapper supporting incomplete stations with UNKNOWN layouts."""

    station_code: str
    graph: Optional[StationGraph]
    availability: DataAvailability
    notice: str = ""

    @property
    def is_available(self) -> bool:
        return self.graph is not None and self.graph.has_layout
