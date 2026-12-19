from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, status

from backend.api.dependencies import (
    get_crowd_service,
    get_station_graph_provider,
    get_station_registry,
)
from backend.api.errors import FogModeAPIError
from backend.api.routers.stations import build_station_zones_payload
from backend.api.schemas import CrowdReportInput
from backend.api.serialization import to_jsonable
from backend.providers.interfaces import StationGraphProvider, StationRegistryProvider
from backend.services.crowd_service import (
    CrowdService,
    CrowdServiceError,
    DuplicateCrowdReportError,
    StationNotRegisteredError,
)

router = APIRouter(prefix="/crowd", tags=["crowd"])


def _raise_crowd_http_error(exc: CrowdServiceError, *, not_found_on_unregistered: bool) -> None:
    if isinstance(exc, DuplicateCrowdReportError):
        raise FogModeAPIError(429, exc.error_code, str(exc)) from exc
    if isinstance(exc, StationNotRegisteredError) and not_found_on_unregistered:
        raise FogModeAPIError(404, exc.error_code, str(exc)) from exc
    raise FogModeAPIError(422, exc.error_code, str(exc)) from exc


@router.get("/zones/{station_code}")
def list_crowd_zones(
    station_code: str,
    registry: StationRegistryProvider = Depends(get_station_registry),
    graph_provider: StationGraphProvider = Depends(get_station_graph_provider),
):
    return build_station_zones_payload(station_code, registry, graph_provider)


@router.post("/reports", status_code=status.HTTP_201_CREATED)
def submit_crowd_report(
    payload: CrowdReportInput,
    crowd_service: CrowdService = Depends(get_crowd_service),
):
    try:
        result = crowd_service.submit_report(
            payload.station_code,
            payload.zone_id,
            payload.level,
            payload.observed_at,
            payload.session_id,
            now=datetime.now(timezone.utc),
        )
        est = result.estimate_result
        return {
            "accepted": True,
            "report_id": result.report.report_id,
            "station_code": est.station_code,
            "zone_id": est.zone_id,
            "active_report_count": est.active_report_count,
            "crowd_availability": est.crowd_availability.value,
            "observed_level": est.observed_level,
            "crowd_estimate": to_jsonable(est.crowd_estimate),
            "notice": result.notice,
        }
    except CrowdServiceError as exc:
        _raise_crowd_http_error(exc, not_found_on_unregistered=False)


@router.get("/estimate/{station_code}/{zone_id}")
def get_crowd_estimate(
    station_code: str,
    zone_id: str,
    crowd_service: CrowdService = Depends(get_crowd_service),
):
    try:
        est = crowd_service.estimate_zone(
            station_code,
            zone_id,
            now=datetime.now(timezone.utc),
        )
        return {
            "station_code": est.station_code,
            "zone_id": est.zone_id,
            "crowd_estimate": to_jsonable(est.crowd_estimate),
            "active_report_count": est.active_report_count,
            "data_status": est.data_status,
            "crowd_availability": est.crowd_availability.value,
            "observed_level": est.observed_level,
            "notice": est.notice,
        }
    except CrowdServiceError as exc:
        _raise_crowd_http_error(exc, not_found_on_unregistered=True)
