from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from statistics import NormalDist
from typing import Iterable, Optional

from backend.models.domain import DataSource, RecoveryOption, TicketStatus


TICKET_CERTAINTY = {
    TicketStatus.ALREADY_HELD: 1.00,
    TicketStatus.NEEDS_PURCHASE: 0.80,
    TicketStatus.VALIDITY_UNCONFIRMED: 0.60,
    TicketStatus.UNKNOWN: 0.45,
}


@dataclass(frozen=True)
class RankedRecoveryOption:
    option: RecoveryOption
    scheduled_arrival: datetime
    reach_probability: float
    ticket_certainty: float
    overall_success_probability: float
    slack_minutes: float
    feasibility: str
    explanation: str


@dataclass(frozen=True)
class RecoveryPlan:
    station_code: str
    destination_code: str
    evaluated_at: datetime
    options: tuple[RankedRecoveryOption, ...]
    rejected_count: int
    notice: str


def _aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")


def recommend_recovery_options(
    trains: Iterable[dict],
    station_code: str,
    destination_code: str,
    now: datetime,
    *,
    platform_access_minutes: float,
    boarding_buffer_minutes: float = 5.0,
    ticket_status: TicketStatus = TicketStatus.UNKNOWN,
    ticket_purchase_minutes: float = 10.0,
    unknown_ticket_buffer_minutes: float = 10.0,
    timing_uncertainty_minutes: float = 3.0,
    limit: int = 5,
) -> RecoveryPlan:
    """
    Rank direct onward services by realistic ability to reach the platform,
    ticket readiness, and scheduled destination arrival.

    Ticket certainty multipliers and timing uncertainty are provisional
    product heuristics. This function does not verify ticket rules, availability,
    seat inventory, platform assignment, or permission to board.
    """
    _aware(now, "now")
    if not station_code.strip() or not destination_code.strip():
        raise ValueError("Station and destination codes cannot be empty")
    if station_code == destination_code:
        raise ValueError("Recovery destination must differ from interchange")
    durations = (platform_access_minutes, boarding_buffer_minutes,
                 ticket_purchase_minutes, unknown_ticket_buffer_minutes,
                 timing_uncertainty_minutes)
    if any(not isfinite(x) or x < 0 for x in durations):
        raise ValueError("All durations must be finite and non-negative")
    if timing_uncertainty_minutes == 0:
        raise ValueError("timing_uncertainty_minutes must be greater than zero")
    if limit < 1:
        raise ValueError("limit must be at least 1")

    ticket_factor = TICKET_CERTAINTY[ticket_status]
    ranked = []
    rejected = 0
    normal = NormalDist()

    for train in trains:
        if train.get("origin_code") != station_code or train.get("destination_code") != destination_code:
            continue
        try:
            departure = datetime.fromisoformat(train["departure"])
            arrival = datetime.fromisoformat(train["arrival"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("Candidate train has invalid departure/arrival timestamps") from exc
        _aware(departure, "candidate departure")
        _aware(arrival, "candidate arrival")
        if arrival <= departure:
            raise ValueError("Candidate arrival must be after departure")
        if departure <= now:
            rejected += 1
            continue

        ticket_action = 0.0
        if ticket_status == TicketStatus.NEEDS_PURCHASE:
            ticket_action = ticket_purchase_minutes
        elif ticket_status in {TicketStatus.UNKNOWN, TicketStatus.VALIDITY_UNCONFIRMED}:
            ticket_action = unknown_ticket_buffer_minutes

        required = platform_access_minutes + boarding_buffer_minutes + ticket_action
        available = (departure - now).total_seconds() / 60.0
        slack = available - required
        reach_probability = normal.cdf(slack / timing_uncertainty_minutes)
        overall = reach_probability * ticket_factor

        if overall >= 0.75:
            feasibility = "LIKELY"
        elif overall >= 0.40:
            feasibility = "UNCERTAIN"
        else:
            feasibility = "UNLIKELY"

        if ticket_status == TicketStatus.ALREADY_HELD:
            ticket_note = "Ticket marked as already held; passenger must still confirm validity for this service."
        elif ticket_status == TicketStatus.NEEDS_PURCHASE:
            ticket_note = "Purchase time is included as an estimate; actual ticket availability and validity are not verified."
        else:
            ticket_note = "Ticket status or validity is unresolved; confirm with an authorised railway channel before boarding."

        source_value = train.get("source", "SIMULATED")
        try:
            source = DataSource(source_value)
        except ValueError:
            raise ValueError(f"Unsupported train data source: {source_value}")

        option = RecoveryOption(
            recovery_id=f"{train['train_number']}:{station_code}:{destination_code}",
            train_number=str(train["train_number"]),
            departure_station=station_code,
            destination_station=destination_code,
            departure_time=departure,
            required_action_minutes=round(required, 2),
            available_minutes=round(available, 2),
            success_probability=round(overall, 4),
            ticket_status=ticket_status,
            source=source,
        )
        ranked.append(RankedRecoveryOption(
            option=option,
            scheduled_arrival=arrival,
            reach_probability=round(reach_probability, 4),
            ticket_certainty=ticket_factor,
            overall_success_probability=round(overall, 4),
            slack_minutes=round(slack, 2),
            feasibility=feasibility,
            explanation=(
                f"{ticket_note} Platform access, boarding buffer, and ticket action "
                f"require an estimated {required:.1f} minutes; {available:.1f} minutes "
                f"remain before departure."
            ),
        ))

    ranked.sort(key=lambda item: (
        -item.overall_success_probability,
        item.scheduled_arrival,
        item.option.departure_time,
        item.option.train_number,
    ))

    notice = (
        "Recovery suggestions are estimates, not confirmed reservations or boarding authority. "
        "Ticket availability, ticket validity, platform, service operation, and live train status "
        "must be checked through authorised railway channels. Demo timetable entries are simulated."
    )
    return RecoveryPlan(
        station_code=station_code,
        destination_code=destination_code,
        evaluated_at=now,
        options=tuple(ranked[:limit]),
        rejected_count=rejected,
        notice=notice,
    )
