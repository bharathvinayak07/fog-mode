from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from backend.api.dependencies import (
    get_crowd_service,
    get_station_registry,
    get_timetable_provider,
    get_workflow,
)
from backend.api.errors import FogModeAPIError
from backend.api.schemas import JourneyEvaluationRequest, ObservationInput
from backend.api.serialization import to_jsonable
from backend.models.domain import (
    CrowdEstimate,
    Journey,
    TicketContext,
    TrainLeg,
    TrainObservation,
)
from backend.providers.interfaces import StationRegistryProvider, TimetableProvider
from backend.services.crowd_service import CrowdService
from backend.services.journey_workflow import JourneyWorkflow

router = APIRouter(prefix="/journeys", tags=["journeys"])


@router.get("/trains")
def list_scheduled_trains(
    origin_code: Optional[str] = Query(default=None),
    destination_code: Optional[str] = Query(default=None),
    timetable_provider: TimetableProvider = Depends(get_timetable_provider),
):
    trains = timetable_provider.list_trains(
        origin_code=origin_code,
        destination_code=destination_code,
    )
    return {
        "availability": timetable_provider.get_availability().value,
        "data_notice": getattr(
            timetable_provider,
            "data_notice",
            "SIMULATED DEMO TIMETABLE. Not live railway information.",
        ),
        "count": len(trains),
        "trains": trains,
    }


def _to_observation(obs: ObservationInput | None) -> TrainObservation | None:
    if obs is None:
        return None
    return TrainObservation(
        train_number=obs.train_number,
        station_code=obs.station_code,
        event_type=obs.event_type,
        predicted_time=obs.predicted_time,
        observed_at=obs.observed_at,
        source=obs.source,
        delay_minutes=obs.delay_minutes,
        platform=obs.platform,
        confidence=obs.confidence,
    )


@router.post("/evaluate")
def evaluate_journey(
    payload: JourneyEvaluationRequest,
    registry: StationRegistryProvider = Depends(get_station_registry),
    crowd_service: CrowdService = Depends(get_crowd_service),
    workflow: JourneyWorkflow = Depends(get_workflow),
):
    if not registry.station_exists(payload.interchange_code):
        raise FogModeAPIError(
            422,
            "STATION_NOT_REGISTERED",
            f"Interchange station '{payload.interchange_code}' is not registered.",
            context={"station_code": payload.interchange_code},
        )

    try:
        legs = tuple(
            TrainLeg(
                train_number=leg.train_number,
                origin_code=leg.origin_code,
                destination_code=leg.destination_code,
                scheduled_departure=leg.scheduled_departure,
                scheduled_arrival=leg.scheduled_arrival,
            )
            for leg in payload.legs
        )
        journey = Journey(
            journey_id=payload.journey_id,
            passenger_ref=payload.passenger_ref,
            origin_code=payload.origin_code,
            destination_code=payload.destination_code,
            legs=legs,
            interchange_code=payload.interchange_code,
            created_at=payload.evaluated_at,
        )

        crowd = [
            CrowdEstimate(
                station_code=c.station_code,
                zone_id=c.zone_id,
                cci=c.cci,
                level=c.level,
                confidence=c.confidence,
                estimated_at=c.estimated_at,
            )
            for c in payload.crowd_estimates
        ]
        supplied_zones = {c.zone_id for c in crowd}
        candidate_zones = {
            z
            for z in (payload.start_platform_zone, payload.destination_platform_zone)
            if z
        }
        missing_zones = candidate_zones - supplied_zones
        if missing_zones:
            crowd.extend(
                crowd_service.collect_zone_estimates(
                    payload.interchange_code,
                    missing_zones,
                    now=payload.evaluated_at,
                )
            )

        ticket = TicketContext(
            connecting_ticket_status=payload.ticket_context.connecting_ticket_status,
            alternative_ticket_status=payload.ticket_context.alternative_ticket_status,
            preferred_purchase_method=payload.ticket_context.preferred_purchase_method,
            ticket_validity_verified=payload.ticket_context.ticket_validity_verified,
        )

        result = workflow.evaluate(
            journey,
            payload.evaluated_at,
            start_platform_zone=payload.start_platform_zone,
            destination_platform_zone=payload.destination_platform_zone,
            crowd_estimates=crowd,
            incoming_arrival_observation=_to_observation(payload.incoming_arrival_observation),
            connecting_departure_observation=_to_observation(payload.connecting_departure_observation),
            ticket_context=ticket,
            data_is_fresh=payload.data_is_fresh,
            simulations=payload.simulations,
            seed=payload.seed,
            step_free_only=payload.step_free_only,
            fallback_transfer_minutes=payload.fallback_transfer_minutes,
        )
        return JSONResponse(content=to_jsonable(result))
    except (ValueError, KeyError) as exc:
        raise FogModeAPIError(
            422,
            "JOURNEY_EVALUATION_ERROR",
            str(exc),
        ) from exc
