from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from backend.models.domain import TrainLeg, TrainObservation


@dataclass(frozen=True)
class PredictionResult:
    train_number: str
    event_type: str
    station_code: str
    scheduled_time: datetime
    predicted_time: datetime
    lower_time: datetime
    upper_time: datetime
    delay_minutes: float
    uncertainty_minutes: float
    confidence: float
    observation_age_minutes: Optional[float]
    explanation: str


def _minutes_between(later: datetime, earlier: datetime) -> float:
    return (later - earlier).total_seconds() / 60.0


def predict_leg_event(
    leg: TrainLeg,
    event_type: str,
    now: datetime,
    observation: Optional[TrainObservation] = None,
    base_uncertainty_minutes: float = 5.0,
    stale_after_minutes: float = 15.0,
) -> PredictionResult:
    """
    Produce a transparent, heuristic prediction for one leg's arrival/departure.

    An observation is used only when it refers to this train and the requested
    event at the corresponding endpoint. This prototype does not learn from
    historical train data and its intervals are not statistically calibrated.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if event_type not in {"ARRIVAL", "DEPARTURE"}:
        raise ValueError("event_type must be ARRIVAL or DEPARTURE")
    if base_uncertainty_minutes <= 0:
        raise ValueError("base_uncertainty_minutes must be positive")
    if stale_after_minutes <= 0:
        raise ValueError("stale_after_minutes must be positive")

    if event_type == "ARRIVAL":
        station_code = leg.destination_code
        scheduled = leg.scheduled_arrival
    else:
        station_code = leg.origin_code
        scheduled = leg.scheduled_departure

    delay = 0.0
    uncertainty = float(base_uncertainty_minutes)
    confidence = 0.35
    age = None
    explanation = "No matching operational observation; using schedule with a wide heuristic interval."

    if observation is not None:
        if observation.train_number != leg.train_number:
            raise ValueError("Observation train number does not match leg")
        if observation.event_type != event_type or observation.station_code != station_code:
            raise ValueError("Observation does not match requested train event and station")
        age = max(0.0, _minutes_between(now, observation.observed_at))

        if observation.delay_minutes is not None:
            delay = float(observation.delay_minutes)
        else:
            delay = _minutes_between(observation.predicted_time, scheduled)

        # Stale updates are retained but become progressively less certain.
        stale_factor = 1.0 + max(0.0, age - stale_after_minutes) / stale_after_minutes
        uncertainty *= stale_factor
        source_confidence = observation.confidence if observation.confidence is not None else 0.65
        freshness = 1.0 if age <= stale_after_minutes else stale_after_minutes / age
        confidence = max(0.05, min(0.95, source_confidence * freshness))
        explanation = (
            "Prediction uses the matching observation; uncertainty expands as the "
            "observation gets older. This is a heuristic, not a learned forecast."
        )

    predicted = scheduled + timedelta(minutes=delay)
    # A 90% central interval under a normal approximation (1.645 sigma).
    half_width = 1.645 * uncertainty
    lower = predicted - timedelta(minutes=half_width)
    upper = predicted + timedelta(minutes=half_width)

    return PredictionResult(
        train_number=leg.train_number,
        event_type=event_type,
        station_code=station_code,
        scheduled_time=scheduled,
        predicted_time=predicted,
        lower_time=lower,
        upper_time=upper,
        delay_minutes=delay,
        uncertainty_minutes=uncertainty,
        confidence=confidence,
        observation_age_minutes=age,
        explanation=explanation,
    )


def predict_arrival(
    leg: TrainLeg,
    now: datetime,
    observation: Optional[TrainObservation] = None,
    **kwargs,
) -> PredictionResult:
    return predict_leg_event(leg, "ARRIVAL", now, observation, **kwargs)


def predict_departure(
    leg: TrainLeg,
    now: datetime,
    observation: Optional[TrainObservation] = None,
    **kwargs,
) -> PredictionResult:
    return predict_leg_event(leg, "DEPARTURE", now, observation, **kwargs)
