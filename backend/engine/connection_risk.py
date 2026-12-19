from __future__ import annotations

from dataclasses import dataclass
from random import Random
from typing import Optional

from backend.engine.train_prediction import PredictionResult
from backend.models.domain import RiskLevel


@dataclass(frozen=True)
class ConnectionRiskResult:
    arrival_train: str
    connecting_train: str
    interchange_station: str
    transfer_minutes: float
    transfer_uncertainty_minutes: float
    simulated_connections: int
    missed_connections: int
    miss_probability: float
    risk_level: RiskLevel
    estimated_margin_minutes: float
    confidence: float
    method: str
    explanation: str
    layout_availability: str = "SIMULATED"


def classify_risk(probability: float) -> RiskLevel:
    """Map estimated miss probability to an understandable risk band."""
    if not 0 <= probability <= 1:
        raise ValueError("probability must be between 0 and 1")
    if probability < 0.10:
        return RiskLevel.LOW
    if probability < 0.30:
        return RiskLevel.MODERATE
    if probability < 0.60:
        return RiskLevel.HIGH
    return RiskLevel.CRITICAL


def estimate_connection_risk(
    arrival: PredictionResult,
    departure: PredictionResult,
    transfer_minutes: float,
    transfer_uncertainty_minutes: float = 2.0,
    simulations: int = 10000,
    seed: Optional[int] = 42,
    *,
    layout_available: bool = True,
    layout_availability: str = "SIMULATED",
) -> ConnectionRiskResult:
    """Estimate P(departure - arrival - transfer < 0) with Monte Carlo.

    Arrival and departure prediction errors are treated as independent normal
    variables, and transfer duration is a normal variable clipped at zero.
    Risk probability (miss likelihood) and confidence (evidence quality) are
    tracked as separate concepts: missing station layout reduces confidence
    without masking tight or comfortable connection margins.
    """
    if arrival.event_type != "ARRIVAL":
        raise ValueError("arrival input must be an ARRIVAL prediction")
    if departure.event_type != "DEPARTURE":
        raise ValueError("departure input must be a DEPARTURE prediction")
    if arrival.station_code != departure.station_code:
        raise ValueError("Both train events must refer to the same interchange station")
    if arrival.predicted_time.tzinfo is None or arrival.predicted_time.utcoffset() is None:
        raise ValueError("arrival prediction time must be timezone-aware")
    if departure.predicted_time.tzinfo is None or departure.predicted_time.utcoffset() is None:
        raise ValueError("departure prediction time must be timezone-aware")
    if transfer_minutes < 0 or transfer_uncertainty_minutes < 0:
        raise ValueError("Transfer duration and uncertainty cannot be negative")
    if simulations < 100:
        raise ValueError("simulations must be at least 100")
    if arrival.uncertainty_minutes < 0 or departure.uncertainty_minutes < 0:
        raise ValueError("Prediction uncertainty cannot be negative")

    mean_margin = (departure.predicted_time - arrival.predicted_time).total_seconds() / 60.0 - transfer_minutes
    rng = Random(seed)
    misses = 0
    for _ in range(simulations):
        sampled_arrival = arrival.predicted_time.timestamp() / 60.0 + rng.gauss(0, arrival.uncertainty_minutes)
        sampled_departure = departure.predicted_time.timestamp() / 60.0 + rng.gauss(0, departure.uncertainty_minutes)
        sampled_transfer = max(0.0, rng.gauss(transfer_minutes, transfer_uncertainty_minutes))
        if sampled_departure - sampled_arrival - sampled_transfer < 0:
            misses += 1

    probability = misses / simulations
    train_confidence = max(0.0, min(arrival.confidence, departure.confidence))
    if layout_available:
        confidence = train_confidence
        layout_note = ""
    else:
        # Layout is UNKNOWN/UNAVAILABLE: reduce overall confidence sharply while
        # keeping miss_probability independent of evidence quality.
        confidence = min(train_confidence * 0.4, 0.2)
        layout_note = (
            f" Station layout is {layout_availability}; confidence is reduced because "
            "transfer time uses an unverified fallback estimate rather than a station route."
        )

    return ConnectionRiskResult(
        arrival_train=arrival.train_number,
        connecting_train=departure.train_number,
        interchange_station=arrival.station_code,
        transfer_minutes=round(transfer_minutes, 2),
        transfer_uncertainty_minutes=round(transfer_uncertainty_minutes, 2),
        simulated_connections=simulations,
        missed_connections=misses,
        miss_probability=round(probability, 4),
        risk_level=classify_risk(probability),
        estimated_margin_minutes=round(mean_margin, 2),
        confidence=round(confidence, 3),
        method="Monte Carlo; independent normal train-time errors; non-negative normal transfer duration",
        explanation=(
            "Estimated from sampled arrival, departure, and transfer times. "
            "Miss probability and confidence are separate: probability reflects simulated "
            "margin while confidence reflects data availability and freshness."
            + layout_note
        ),
        layout_availability=layout_availability,
    )
