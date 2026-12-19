from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Optional


def require_aware(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must be timezone-aware")


class CrowdLevel(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    SEVERE = "SEVERE"


class DataSource(str, Enum):
    LIVE_PROVIDER = "LIVE_PROVIDER"
    USER_REPORT = "USER_REPORT"
    HISTORICAL = "HISTORICAL"
    SIMULATED = "SIMULATED"
    MANUAL = "MANUAL"


class DataAvailability(str, Enum):
    """Explicit provenance and availability classification for station and feed data."""

    VERIFIED = "VERIFIED"
    ESTIMATED = "ESTIMATED"
    REPORTED = "REPORTED"
    SIMULATED = "SIMULATED"
    UNAVAILABLE = "UNAVAILABLE"
    UNKNOWN = "UNKNOWN"


class JourneyStatus(str, Enum):
    PLANNED = "PLANNED"
    MONITORING = "MONITORING"
    AT_RISK = "AT_RISK"
    MISSED = "MISSED"
    RECOVERING = "RECOVERING"
    COMPLETED = "COMPLETED"


class TicketStatus(str, Enum):
    UNKNOWN = "UNKNOWN"
    ALREADY_HELD = "ALREADY_HELD"
    NEEDS_PURCHASE = "NEEDS_PURCHASE"
    VALIDITY_UNCONFIRMED = "VALIDITY_UNCONFIRMED"


class RiskLevel(str, Enum):
    LOW = "LOW"
    MODERATE = "MODERATE"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


@dataclass(frozen=True)
class TrainLeg:
    train_number: str
    origin_code: str
    destination_code: str
    scheduled_departure: datetime
    scheduled_arrival: datetime

    def __post_init__(self):
        require_aware(self.scheduled_departure, "scheduled_departure")
        require_aware(self.scheduled_arrival, "scheduled_arrival")
        if not self.train_number.strip():
            raise ValueError("train_number cannot be empty")
        if self.origin_code == self.destination_code:
            raise ValueError("Origin and destination must differ")
        if self.scheduled_arrival <= self.scheduled_departure:
            raise ValueError("Arrival must be after departure")


@dataclass(frozen=True)
class Journey:
    journey_id: str
    passenger_ref: str
    origin_code: str
    destination_code: str
    legs: tuple[TrainLeg, ...]
    interchange_code: str
    status: JourneyStatus = JourneyStatus.PLANNED
    created_at: datetime = field(default_factory=lambda: datetime.now().astimezone())

    def __post_init__(self):
        require_aware(self.created_at, "created_at")
        if len(self.legs) < 2:
            raise ValueError("A connecting journey needs at least two legs")
        if self.legs[0].origin_code != self.origin_code:
            raise ValueError("First leg origin must match journey origin")
        if self.legs[-1].destination_code != self.destination_code:
            raise ValueError("Last leg destination must match journey destination")
        for first, second in zip(self.legs, self.legs[1:]):
            if first.destination_code != second.origin_code:
                raise ValueError("Adjacent legs must connect at the same station")
        if self.legs[0].destination_code != self.interchange_code:
            raise ValueError("Interchange must be the first leg destination")


@dataclass(frozen=True)
class TrainObservation:
    train_number: str
    station_code: str
    event_type: str
    predicted_time: datetime
    observed_at: datetime
    source: DataSource
    delay_minutes: Optional[float] = None
    platform: Optional[str] = None
    confidence: Optional[float] = None

    def __post_init__(self):
        require_aware(self.predicted_time, "predicted_time")
        require_aware(self.observed_at, "observed_at")
        if self.event_type not in {"ARRIVAL", "DEPARTURE"}:
            raise ValueError("event_type must be ARRIVAL or DEPARTURE")
        if self.confidence is not None and not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")


@dataclass(frozen=True)
class ObservationLookupResult:
    """Result from a LiveObservationProvider distinguishing available vs unavailable feeds."""

    train_number: str
    station_code: str
    event_type: str
    observation: Optional[TrainObservation]
    availability: DataAvailability
    source: Optional[DataSource] = None
    notice: str = ""

    def __post_init__(self):
        if self.event_type not in {"ARRIVAL", "DEPARTURE"}:
            raise ValueError("event_type must be ARRIVAL or DEPARTURE")
        if self.observation is not None and self.availability in {
            DataAvailability.UNAVAILABLE,
            DataAvailability.UNKNOWN,
        }:
            raise ValueError("An observation cannot have UNAVAILABLE or UNKNOWN availability")


@dataclass(frozen=True)
class CrowdReport:
    report_id: str
    station_code: str
    zone_id: str
    level: CrowdLevel
    observed_at: datetime
    source: DataSource = DataSource.USER_REPORT
    expires_at: Optional[datetime] = None
    pseudonymous_session_id: Optional[str] = None

    def __post_init__(self):
        require_aware(self.observed_at, "observed_at")
        if self.expires_at is not None:
            require_aware(self.expires_at, "expires_at")
            if self.expires_at <= self.observed_at:
                raise ValueError("Expiry must be after observation")


@dataclass(frozen=True)
class CrowdEstimate:
    station_code: str
    zone_id: str
    cci: float
    level: CrowdLevel
    confidence: float
    estimated_at: datetime

    def __post_init__(self):
        require_aware(self.estimated_at, "estimated_at")
        if not 0 <= self.cci <= 100:
            raise ValueError("CCI must be between 0 and 100")
        if not 0 <= self.confidence <= 1:
            raise ValueError("Confidence must be between 0 and 1")


@dataclass(frozen=True)
class TicketContext:
    connecting_ticket_status: TicketStatus = TicketStatus.UNKNOWN
    alternative_ticket_status: TicketStatus = TicketStatus.UNKNOWN
    preferred_purchase_method: Optional[str] = None
    ticket_validity_verified: bool = False


@dataclass(frozen=True)
class RecoveryOption:
    recovery_id: str
    train_number: str
    departure_station: str
    destination_station: str
    departure_time: datetime
    required_action_minutes: float
    available_minutes: float
    success_probability: Optional[float]
    ticket_status: TicketStatus
    source: DataSource

    def __post_init__(self):
        require_aware(self.departure_time, "departure_time")
        if self.required_action_minutes < 0 or self.available_minutes < 0:
            raise ValueError("Durations cannot be negative")
        if self.success_probability is not None and not 0 <= self.success_probability <= 1:
            raise ValueError("Success probability must be between 0 and 1")
