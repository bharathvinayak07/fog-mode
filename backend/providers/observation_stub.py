from __future__ import annotations

from datetime import datetime
from typing import Iterable, Optional

from backend.models.domain import (
    DataAvailability,
    DataSource,
    ObservationLookupResult,
    TrainObservation,
    require_aware,
)
from backend.providers.interfaces import LiveObservationProvider


def availability_for_source(source: DataSource) -> DataAvailability:
    mapping = {
        DataSource.LIVE_PROVIDER: DataAvailability.VERIFIED,
        DataSource.USER_REPORT: DataAvailability.REPORTED,
        DataSource.SIMULATED: DataAvailability.SIMULATED,
        DataSource.HISTORICAL: DataAvailability.ESTIMATED,
        DataSource.MANUAL: DataAvailability.ESTIMATED,
    }
    return mapping.get(source, DataAvailability.UNKNOWN)


class UnavailableLiveObservationProvider(LiveObservationProvider):
    """Default observation provider when no authorised railway live feed is connected."""

    def get_observation(
        self,
        train_number: str,
        station_code: str,
        event_type: str,
        at_time: datetime,
    ) -> ObservationLookupResult:
        require_aware(at_time, "at_time")
        event = event_type.strip().upper()
        return ObservationLookupResult(
            train_number=str(train_number).strip(),
            station_code=station_code.strip().upper(),
            event_type=event,
            observation=None,
            availability=DataAvailability.UNAVAILABLE,
            source=None,
            notice="No authorised live railway feed is connected; live running status is unavailable.",
        )

    def get_availability(self) -> DataAvailability:
        return DataAvailability.UNAVAILABLE


class CallerSuppliedObservationProvider(LiveObservationProvider):
    """Resolves caller-supplied observations and delegates missing lookups to a fallback provider."""

    def __init__(
        self,
        observations: Iterable[TrainObservation] = (),
        fallback: Optional[LiveObservationProvider] = None,
    ):
        self._fallback = fallback or UnavailableLiveObservationProvider()
        self._observations: dict[tuple[str, str, str], TrainObservation] = {}
        for obs in observations:
            if obs is not None:
                key = (obs.train_number.strip(), obs.station_code.strip().upper(), obs.event_type)
                self._observations[key] = obs

    def get_observation(
        self,
        train_number: str,
        station_code: str,
        event_type: str,
        at_time: datetime,
    ) -> ObservationLookupResult:
        require_aware(at_time, "at_time")
        number = str(train_number).strip()
        code = station_code.strip().upper()
        event = event_type.strip().upper()
        obs = self._observations.get((number, code, event))
        if obs is not None:
            return ObservationLookupResult(
                train_number=number,
                station_code=code,
                event_type=event,
                observation=obs,
                availability=availability_for_source(obs.source),
                source=obs.source,
                notice=f"Using caller-supplied {obs.source.value} observation.",
            )
        return self._fallback.get_observation(number, code, event, at_time)

    def get_availability(self) -> DataAvailability:
        if not self._observations:
            return self._fallback.get_availability()
        sources = {obs.source for obs in self._observations.values()}
        if len(sources) == 1:
            return availability_for_source(next(iter(sources)))
        return DataAvailability.ESTIMATED
