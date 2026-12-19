from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Optional

from backend.models.domain import DataAvailability
from backend.providers.interfaces import TimetableProvider
from backend.services.train_service import (
    find_onward_trains as _find_onward,
    find_train_by_number,
    load_train_schedules_payload,
)


class JsonTimetableProvider(TimetableProvider):
    """Static JSON-backed timetable provider separated from live running observations."""

    def __init__(self, schedules_path: str | Path):
        self.schedules_path = Path(schedules_path)
        self._trains, self.data_notice = load_train_schedules_payload(self.schedules_path)

    def list_trains(
        self,
        origin_code: Optional[str] = None,
        destination_code: Optional[str] = None,
    ) -> list[dict]:
        origin = origin_code.strip().upper() if origin_code else None
        dest = destination_code.strip().upper() if destination_code else None
        return [
            dict(train)
            for train in self._trains
            if (origin is None or train["origin_code"] == origin)
            and (dest is None or train["destination_code"] == dest)
        ]

    def find_onward_trains(
        self,
        station_code: str,
        destination_code: str,
        after: datetime,
        limit: int = 5,
    ) -> list[dict]:
        return _find_onward(self._trains, station_code, destination_code, after, limit=limit)

    def find_train(self, train_number: str) -> Optional[dict]:
        found = find_train_by_number(self._trains, train_number)
        return dict(found) if found is not None else None

    def get_availability(self) -> DataAvailability:
        if not self._trains:
            return DataAvailability.UNAVAILABLE
        sources = {t["source"] for t in self._trains}
        if sources == {"SIMULATED"}:
            return DataAvailability.SIMULATED
        if "LIVE_PROVIDER" in sources and len(sources) == 1:
            return DataAvailability.VERIFIED
        return DataAvailability.ESTIMATED
