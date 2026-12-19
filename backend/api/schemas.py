from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.models.domain import CrowdLevel, DataSource, TicketStatus


def _require_aware(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone offset")
    return value


class APIModel(BaseModel):
    model_config = ConfigDict(use_enum_values=False)


class TrainLegInput(APIModel):
    train_number: str = Field(min_length=1, max_length=20)
    origin_code: str = Field(min_length=2, max_length=10)
    destination_code: str = Field(min_length=2, max_length=10)
    scheduled_departure: datetime
    scheduled_arrival: datetime

    @field_validator("origin_code", "destination_code")
    @classmethod
    def upper_code(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("scheduled_departure", "scheduled_arrival")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        return _require_aware(value, "Timestamp")


class ObservationInput(APIModel):
    train_number: str = Field(min_length=1, max_length=20)
    station_code: str = Field(min_length=2, max_length=10)
    event_type: str
    predicted_time: datetime
    observed_at: datetime
    source: DataSource = DataSource.SIMULATED
    delay_minutes: Optional[float] = None
    platform: Optional[str] = None
    confidence: Optional[float] = Field(default=None, ge=0, le=1)

    @field_validator("station_code")
    @classmethod
    def upper_station(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("predicted_time", "observed_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        return _require_aware(value, "Timestamp")

    @field_validator("event_type")
    @classmethod
    def event(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in {"ARRIVAL", "DEPARTURE"}:
            raise ValueError("event_type must be ARRIVAL or DEPARTURE")
        return normalized


class CrowdEstimateInput(APIModel):
    station_code: str = Field(min_length=2, max_length=10)
    zone_id: str = Field(min_length=1, max_length=40)
    cci: float = Field(ge=0, le=100)
    level: CrowdLevel
    confidence: float = Field(ge=0, le=1)
    estimated_at: datetime

    @field_validator("station_code")
    @classmethod
    def upper_station(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("estimated_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        return _require_aware(value, "estimated_at")


class TicketContextInput(APIModel):
    connecting_ticket_status: TicketStatus = TicketStatus.UNKNOWN
    alternative_ticket_status: TicketStatus = TicketStatus.UNKNOWN
    preferred_purchase_method: Optional[str] = None
    ticket_validity_verified: bool = False


class JourneyEvaluationRequest(APIModel):
    journey_id: str = Field(min_length=1, max_length=80)
    passenger_ref: str = Field(default="LOCAL-DEMO", min_length=1, max_length=80)
    origin_code: str = Field(min_length=2, max_length=10)
    destination_code: str = Field(min_length=2, max_length=10)
    interchange_code: str = Field(min_length=2, max_length=10)
    legs: list[TrainLegInput] = Field(min_length=2, max_length=2)
    evaluated_at: datetime
    start_platform_zone: Optional[str] = None
    destination_platform_zone: Optional[str] = None
    crowd_estimates: list[CrowdEstimateInput] = Field(default_factory=list)
    incoming_arrival_observation: Optional[ObservationInput] = None
    connecting_departure_observation: Optional[ObservationInput] = None
    ticket_context: TicketContextInput = Field(default_factory=TicketContextInput)
    data_is_fresh: bool = True
    simulations: int = Field(default=5000, ge=500, le=50000)
    seed: Optional[int] = 42
    step_free_only: bool = False
    fallback_transfer_minutes: Optional[float] = Field(default=None, gt=0, le=180)

    @field_validator("origin_code", "destination_code", "interchange_code")
    @classmethod
    def upper_station(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("evaluated_at")
    @classmethod
    def aware(cls, value: datetime) -> datetime:
        return _require_aware(value, "evaluated_at")


class CrowdReportInput(APIModel):
    station_code: str = Field(min_length=2, max_length=10)
    zone_id: str = Field(min_length=1, max_length=40)
    level: CrowdLevel
    observed_at: datetime
    session_id: str = Field(min_length=8, max_length=80)

    @field_validator("station_code")
    @classmethod
    def upper_station(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("observed_at")
    @classmethod
    def observed_time_must_be_aware(cls, value: datetime) -> datetime:
        return _require_aware(value, "observed_at")
