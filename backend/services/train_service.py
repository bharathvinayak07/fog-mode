from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Optional


class TrainDataError(ValueError):
    """Raised when train schedule or observation data is invalid."""


def validate_train_record(train: dict) -> dict:
    """Validate and normalize one train schedule record."""
    if not isinstance(train, dict):
        raise TrainDataError("Each train record must be a JSON object.")

    required = {
        "train_number",
        "origin_code",
        "destination_code",
        "departure",
        "arrival",
        "source",
    }
    if not required.issubset(train):
        raise TrainDataError(f"Train record missing fields: {required - set(train)}")

    number = str(train["train_number"]).strip()
    if not number:
        raise TrainDataError("Train number cannot be empty.")

    origin = str(train["origin_code"]).strip().upper()
    destination = str(train["destination_code"]).strip().upper()
    if not origin or not destination:
        raise TrainDataError(f"Train {number} origin and destination codes cannot be empty.")
    if origin == destination:
        raise TrainDataError(f"Train {number} origin and destination must differ.")

    if train["source"] not in {"SIMULATED", "LIVE_PROVIDER", "MANUAL"}:
        raise TrainDataError(f"Unsupported source for train {number}")

    try:
        departure = datetime.fromisoformat(train["departure"])
        arrival = datetime.fromisoformat(train["arrival"])
    except (TypeError, ValueError) as exc:
        raise TrainDataError(f"Train {number} has invalid ISO timestamps.") from exc

    if departure.tzinfo is None or departure.utcoffset() is None:
        raise TrainDataError(f"Train {number} departure timestamp must include a timezone offset.")
    if arrival.tzinfo is None or arrival.utcoffset() is None:
        raise TrainDataError(f"Train {number} arrival timestamp must include a timezone offset.")
    if arrival <= departure:
        raise TrainDataError(f"Train {number} arrival must be after departure.")

    normalized = dict(train)
    normalized["train_number"] = number
    normalized["origin_code"] = origin
    normalized["destination_code"] = destination
    return normalized


def load_train_schedules_payload(path: str | Path) -> tuple[list[dict], str]:
    """Load and validate a timetable JSON payload along with its data notice."""
    with Path(path).open("r", encoding="utf-8") as file:
        payload = json.load(file)

    if not isinstance(payload, dict) or not isinstance(payload.get("trains"), list):
        raise TrainDataError("Train data must contain a 'trains' list.")

    seen = set()
    validated = []
    for raw_train in payload["trains"]:
        train = validate_train_record(raw_train)
        number = train["train_number"]
        if number in seen:
            raise TrainDataError(f"Duplicate train number in timetable: {number}")
        seen.add(number)
        validated.append(train)

    notice = str(payload.get("data_notice") or "Timetable data loaded.")
    return validated, notice


def load_train_schedules(path: str | Path) -> list[dict]:
    """Load the local demonstration timetable from a JSON file."""
    trains, _ = load_train_schedules_payload(path)
    return trains


def find_onward_trains(
    trains: list[dict],
    station_code: str,
    destination_code: str,
    after: datetime,
    limit: int = 5,
) -> list[dict]:
    """Find direct sample trains leaving station for destination after a given time."""
    if after.tzinfo is None or after.utcoffset() is None:
        raise ValueError("'after' must be timezone-aware.")
    if limit < 1:
        raise ValueError("limit must be at least 1")

    origin = station_code.strip().upper()
    dest = destination_code.strip().upper()
    matches = []
    for train in trains:
        if train["origin_code"] != origin:
            continue
        if train["destination_code"] != dest:
            continue
        departure = datetime.fromisoformat(train["departure"])
        if departure >= after:
            matches.append(train)

    return sorted(matches, key=lambda item: item["departure"])[:limit]


def find_train_by_number(trains: list[dict], train_number: str) -> Optional[dict]:
    target = str(train_number).strip()
    return next((t for t in trains if str(t["train_number"]) == target), None)
