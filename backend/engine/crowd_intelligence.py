from __future__ import annotations

from datetime import datetime, timedelta
from math import exp, log
from typing import Iterable, Optional

from backend.models.domain import CrowdLevel, CrowdReport, CrowdEstimate


LEVEL_SCORE = {
    CrowdLevel.LOW: 20.0,
    CrowdLevel.NORMAL: 40.0,
    CrowdLevel.HIGH: 70.0,
    CrowdLevel.SEVERE: 90.0,
}


def _aware(value: datetime, name: str) -> None:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{name} must be timezone-aware")


def classify_cci(cci: float) -> CrowdLevel:
    if not 0 <= cci <= 100:
        raise ValueError("CCI must be between 0 and 100")
    if cci < 25:
        return CrowdLevel.LOW
    if cci < 50:
        return CrowdLevel.NORMAL
    if cci < 75:
        return CrowdLevel.HIGH
    return CrowdLevel.SEVERE


def filter_valid_reports(
    reports: Iterable[CrowdReport],
    station_code: str,
    zone_id: str,
    now: datetime,
    max_age_minutes: int = 60,
) -> list[CrowdReport]:
    _aware(now, "now")
    if max_age_minutes <= 0:
        raise ValueError("max_age_minutes must be positive")

    accepted = []
    for report in reports:
        _aware(report.observed_at, "report.observed_at")
        if report.station_code != station_code or report.zone_id != zone_id:
            continue
        if report.observed_at > now + timedelta(minutes=2):
            continue
        if now - report.observed_at > timedelta(minutes=max_age_minutes):
            continue
        if report.expires_at is not None:
            _aware(report.expires_at, "report.expires_at")
            if now >= report.expires_at:
                continue
        accepted.append(report)
    return accepted


def freshness_weight(report: CrowdReport, now: datetime, half_life_minutes: float = 20.0) -> float:
    _aware(now, "now")
    _aware(report.observed_at, "report.observed_at")
    if half_life_minutes <= 0:
        raise ValueError("half_life_minutes must be positive")
    age_minutes = max(0.0, (now - report.observed_at).total_seconds() / 60.0)
    return exp(-log(2) * age_minutes / half_life_minutes)


def weighted_report_score(reports: list[CrowdReport], now: datetime) -> Optional[float]:
    if not reports:
        return None
    weighted_sum = 0.0
    total_weight = 0.0
    for report in reports:
        weight = freshness_weight(report, now)
        weighted_sum += LEVEL_SCORE[report.level] * weight
        total_weight += weight
    if total_weight == 0:
        return None
    return weighted_sum / total_weight


def estimate_crowd(
    station_code: str,
    zone_id: str,
    now: datetime,
    historical_score: Optional[float],
    reports: Iterable[CrowdReport],
) -> CrowdEstimate:
    _aware(now, "now")
    if historical_score is not None and not 0 <= historical_score <= 100:
        raise ValueError("historical_score must be between 0 and 100")

    valid = filter_valid_reports(reports, station_code, zone_id, now)
    report_score = weighted_report_score(valid, now)

    if historical_score is not None and report_score is not None:
        cci = 0.65 * historical_score + 0.35 * report_score
        confidence = min(0.90, 0.35 + 0.12 * len(valid))
    elif historical_score is not None:
        cci = historical_score
        confidence = 0.35
    elif report_score is not None:
        cci = report_score
        confidence = min(0.65, 0.20 + 0.12 * len(valid))
    else:
        # CCI=0 is a storage placeholder only; confidence=0 and no-data status
        # must prevent downstream components from treating this as measured LOW.
        cci = 0.0
        confidence = 0.0

    return CrowdEstimate(
        station_code=station_code,
        zone_id=zone_id,
        cci=round(cci, 1),
        level=classify_cci(cci) if confidence > 0 else CrowdLevel.NORMAL,
        confidence=round(confidence, 2),
        estimated_at=now,
    )
