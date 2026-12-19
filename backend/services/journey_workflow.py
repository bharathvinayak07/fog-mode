from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Optional, Union

from backend.engine.alert_policy import Alert, AlertPolicy
from backend.engine.connection_risk import ConnectionRiskResult, estimate_connection_risk
from backend.engine.journey_state import JourneyDecision, JourneyStateEngine
from backend.engine.recovery_engine import RecoveryPlan, recommend_recovery_options
from backend.engine.station_transfer import (
    estimate_crowd_aware_transfer,
    estimate_unknown_layout_transfer,
)
from backend.engine.train_prediction import PredictionResult, predict_arrival, predict_departure
from backend.models.domain import (
    CrowdEstimate,
    DataAvailability,
    Journey,
    ObservationLookupResult,
    TicketContext,
    TrainLeg,
    TrainObservation,
)
from backend.models.station import StationGraph, StationGraphLookup
from backend.providers.interfaces import (
    LiveObservationProvider,
    StationGraphProvider,
    StationRegistryProvider,
    TimetableProvider,
)
from backend.providers.observation_stub import (
    UnavailableLiveObservationProvider,
    availability_for_source,
)
from backend.services.station_service import build_station_graph
from backend.services.train_service import find_train_by_number


@dataclass(frozen=True)
class JourneyEvaluation:
    journey_id: str
    evaluated_at: datetime
    arrival_prediction: PredictionResult
    departure_prediction: PredictionResult
    transfer: dict
    connection_risk: ConnectionRiskResult
    state_decision: JourneyDecision
    alert: Optional[Alert]
    recovery_plan: Optional[RecoveryPlan]
    data_notice: str
    warnings: tuple[str, ...] = ()
    data_availability: dict[str, str] = field(default_factory=dict)


class JourneyWorkflow:
    """
    Station-independent orchestration layer joining Fog Mode providers and engines.

    Accepts optional registry, station-graph, timetable, and live-observation
    providers while remaining backward-compatible with direct fixture inputs.
    """

    def __init__(
        self,
        state_engine: Optional[JourneyStateEngine] = None,
        alert_policy: Optional[AlertPolicy] = None,
        *,
        station_registry: Optional[StationRegistryProvider] = None,
        station_graph_provider: Optional[StationGraphProvider] = None,
        timetable_provider: Optional[TimetableProvider] = None,
        observation_provider: Optional[LiveObservationProvider] = None,
        default_fallback_transfer_minutes: float = 15.0,
    ):
        self.state_engine = state_engine or JourneyStateEngine()
        self.alert_policy = alert_policy or AlertPolicy()
        self.station_registry = station_registry
        self.station_graph_provider = station_graph_provider
        self.timetable_provider = timetable_provider
        self.observation_provider = observation_provider or UnavailableLiveObservationProvider()
        self.default_fallback_transfer_minutes = default_fallback_transfer_minutes

    def _resolve_station_graph(
        self,
        interchange_code: str,
        explicit_graph: Optional[Union[dict, StationGraph, StationGraphLookup]],
    ) -> StationGraphLookup:
        code = interchange_code.strip().upper()
        if explicit_graph is not None:
            if isinstance(explicit_graph, StationGraphLookup):
                if explicit_graph.station_code != code:
                    raise ValueError("Station graph must match journey interchange")
                return explicit_graph
            graph = (
                explicit_graph
                if isinstance(explicit_graph, StationGraph)
                else build_station_graph(explicit_graph)
            )
            if graph.station_code != code:
                raise ValueError("Station graph must match journey interchange")
            return StationGraphLookup(
                station_code=code,
                graph=graph,
                availability=graph.availability,
                notice=graph.data_notice,
            )

        if self.station_registry is not None and not self.station_registry.station_exists(code):
            raise ValueError(f"Interchange station '{code}' is not registered.")
        if self.station_graph_provider is None:
            raise ValueError("No station_graph or station_graph_provider supplied.")
        return self.station_graph_provider.get_graph(code)

    def _resolve_timetable(self, explicit_schedules: Optional[list[dict]]) -> tuple[list[dict], DataAvailability]:
        if explicit_schedules is not None:
            if not explicit_schedules:
                return [], DataAvailability.UNAVAILABLE
            sources = {t.get("source", "SIMULATED") for t in explicit_schedules}
            avail = DataAvailability.SIMULATED if sources == {"SIMULATED"} else DataAvailability.ESTIMATED
            return explicit_schedules, avail
        if self.timetable_provider is not None:
            return self.timetable_provider.list_trains(), self.timetable_provider.get_availability()
        return [], DataAvailability.UNAVAILABLE

    @staticmethod
    def _validate_leg_against_timetable(leg: TrainLeg, trains: list[dict]) -> None:
        matched = find_train_by_number(trains, leg.train_number)
        if matched is None:
            return
        if matched["origin_code"] != leg.origin_code or matched["destination_code"] != leg.destination_code:
            raise ValueError(
                f"Train {leg.train_number} timetable endpoints "
                f"({matched['origin_code']}->{matched['destination_code']}) "
                f"do not match leg ({leg.origin_code}->{leg.destination_code})."
            )

    def _resolve_observation(
        self,
        leg: TrainLeg,
        event_type: str,
        now: datetime,
        explicit_obs: Optional[TrainObservation],
    ) -> ObservationLookupResult:
        station_code = leg.destination_code if event_type == "ARRIVAL" else leg.origin_code
        if explicit_obs is not None:
            return ObservationLookupResult(
                train_number=leg.train_number,
                station_code=station_code,
                event_type=event_type,
                observation=explicit_obs,
                availability=availability_for_source(explicit_obs.source),
                source=explicit_obs.source,
                notice=f"Using caller-supplied {explicit_obs.source.value} observation.",
            )
        return self.observation_provider.get_observation(leg.train_number, station_code, event_type, now)

    def evaluate(
        self,
        journey: Journey,
        now: datetime,
        station_graph: Optional[Union[dict, StationGraph, StationGraphLookup]] = None,
        start_platform_zone: Optional[str] = None,
        destination_platform_zone: Optional[str] = None,
        crowd_estimates: Iterable[CrowdEstimate] = (),
        train_schedules: Optional[list[dict]] = None,
        *,
        incoming_arrival_observation: Optional[TrainObservation] = None,
        connecting_departure_observation: Optional[TrainObservation] = None,
        ticket_context: Optional[TicketContext] = None,
        data_is_fresh: bool = True,
        simulations: int = 10000,
        seed: Optional[int] = 42,
        step_free_only: bool = False,
        fallback_transfer_minutes: Optional[float] = None,
    ) -> JourneyEvaluation:
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("now must be timezone-aware")
        if len(journey.legs) != 2:
            raise ValueError("The current workflow supports exactly two journey legs")

        graph_lookup = self._resolve_station_graph(journey.interchange_code, station_graph)
        schedules, timetable_availability = self._resolve_timetable(train_schedules)
        incoming_leg, connecting_leg = journey.legs
        self._validate_leg_against_timetable(incoming_leg, schedules)
        self._validate_leg_against_timetable(connecting_leg, schedules)

        ticket_context = ticket_context or TicketContext()
        crowd_list = list(crowd_estimates)

        incoming_lookup = self._resolve_observation(
            incoming_leg, "ARRIVAL", now, incoming_arrival_observation
        )
        connecting_lookup = self._resolve_observation(
            connecting_leg, "DEPARTURE", now, connecting_departure_observation
        )

        arrival_prediction = predict_arrival(
            incoming_leg, now, incoming_lookup.observation
        )
        departure_prediction = predict_departure(
            connecting_leg, now, connecting_lookup.observation
        )

        warnings: list[str] = []
        if graph_lookup.is_available and graph_lookup.graph is not None:
            if not start_platform_zone or not destination_platform_zone:
                raise ValueError("start_platform_zone and destination_platform_zone are required when station layout is available.")
            transfer = estimate_crowd_aware_transfer(
                graph_lookup.graph,
                start_platform_zone,
                destination_platform_zone,
                crowd_list,
                step_free_only=step_free_only,
            )
            transfer_uncertainty = 2.0
            layout_available = True
        else:
            fallback_minutes = (
                self.default_fallback_transfer_minutes
                if fallback_transfer_minutes is None
                else fallback_transfer_minutes
            )
            transfer = estimate_unknown_layout_transfer(
                journey.interchange_code,
                fallback_minutes=fallback_minutes,
                availability=graph_lookup.availability,
                notice=graph_lookup.notice,
            )
            transfer_uncertainty = 5.0
            layout_available = False
            warnings.append(
                f"Interchange {journey.interchange_code} layout is {graph_lookup.availability.value}: "
                f"using an unverified {fallback_minutes:.1f}-minute fallback estimate (ESTIMATED, not measured). "
                "Connection-risk confidence is reduced."
            )

        if incoming_lookup.availability in {DataAvailability.UNAVAILABLE, DataAvailability.UNKNOWN}:
            warnings.append(
                f"Live arrival status for train {incoming_leg.train_number} is {incoming_lookup.availability.value}; "
                "prediction relies on scheduled arrival with a wide uncertainty interval."
            )
        if connecting_lookup.availability in {DataAvailability.UNAVAILABLE, DataAvailability.UNKNOWN}:
            warnings.append(
                f"Live departure status for train {connecting_leg.train_number} is {connecting_lookup.availability.value}; "
                "prediction relies on scheduled departure with a wide uncertainty interval."
            )
        if transfer["confidence"] == 0.0 and layout_available:
            warnings.append(
                f"No recent crowd measurements at {journey.interchange_code}; transfer estimate uses conservative default."
            )

        risk = estimate_connection_risk(
            arrival_prediction,
            departure_prediction,
            transfer["estimated_transfer_minutes"],
            transfer_uncertainty_minutes=transfer_uncertainty,
            simulations=simulations,
            seed=seed,
            layout_available=layout_available,
            layout_availability=graph_lookup.availability.value,
        )

        decision = self.state_engine.evaluate(
            journey.journey_id,
            risk.miss_probability,
            risk.risk_level,
            now,
            data_is_fresh=data_is_fresh,
        )

        alert = None
        if decision.should_alert and decision.alert_key:
            alert = self.alert_policy.create(
                journey.journey_id,
                decision.risk_level,
                now,
                event_key=decision.alert_key,
            )

        recovery_plan = None
        if decision.current_status.value == "AT_RISK":
            recovery_plan = recommend_recovery_options(
                schedules,
                journey.interchange_code,
                journey.destination_code,
                now,
                platform_access_minutes=transfer["estimated_transfer_minutes"],
                ticket_status=ticket_context.alternative_ticket_status,
            )

        crowd_availability = (
            DataAvailability.REPORTED.value
            if any(c.confidence > 0 for c in crowd_list)
            else DataAvailability.UNKNOWN.value
        )

        return JourneyEvaluation(
            journey_id=journey.journey_id,
            evaluated_at=now,
            arrival_prediction=arrival_prediction,
            departure_prediction=departure_prediction,
            transfer=transfer,
            connection_risk=risk,
            state_decision=decision,
            alert=alert,
            recovery_plan=recovery_plan,
            data_notice=(
                "Demo timetable and station layouts may be simulated or unavailable. Train predictions, "
                "crowd adjustments, risk probabilities, and recovery feasibility are heuristic estimates. "
                "Confirm train operation, platform, and ticket validity through authorised railway channels."
            ),
            warnings=tuple(warnings),
            data_availability={
                "station_layout": graph_lookup.availability.value,
                "timetable": timetable_availability.value,
                "incoming_observation": incoming_lookup.availability.value,
                "connecting_observation": connecting_lookup.availability.value,
                "crowd": crowd_availability,
            },
        )
