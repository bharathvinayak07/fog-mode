from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from fastapi import Request

from backend.config import Settings, get_settings
from backend.providers.crowd_memory import InMemoryCrowdReportRepository
from backend.providers.interfaces import (
    CrowdReportRepository,
    LiveObservationProvider,
    StationGraphProvider,
    StationRegistryProvider,
    TimetableProvider,
)
from backend.providers.observation_stub import UnavailableLiveObservationProvider
from backend.providers.station_json import JsonStationGraphProvider, JsonStationRegistryProvider
from backend.providers.timetable_json import JsonTimetableProvider
from backend.services.crowd_service import CrowdService
from backend.services.journey_workflow import JourneyWorkflow


@dataclass
class ServiceContainer:
    settings: Settings
    station_registry: StationRegistryProvider
    station_graph_provider: StationGraphProvider
    timetable_provider: TimetableProvider
    observation_provider: LiveObservationProvider
    crowd_repository: CrowdReportRepository
    crowd_service: CrowdService
    workflow: JourneyWorkflow


def _build_crowd_repository(cfg: Settings) -> CrowdReportRepository:
    if cfg.storage_backend == "dynamodb":
        # Lazy import ensures local memory mode does not import boto3.
        from backend.providers.crowd_dynamodb import DynamoDBCrowdReportRepository

        return DynamoDBCrowdReportRepository(
            table_name=cfg.crowd_table_name,
            region_name=cfg.aws_region,
        )
    return InMemoryCrowdReportRepository()


def create_container(settings: Optional[Settings] = None) -> ServiceContainer:
    cfg = settings or get_settings()
    registry = JsonStationRegistryProvider(cfg.station_registry_path)
    graph_provider = JsonStationGraphProvider(registry, cfg.station_graphs_dir)
    timetable_provider = JsonTimetableProvider(cfg.train_schedules_path)
    observation_provider = UnavailableLiveObservationProvider()
    crowd_repository = _build_crowd_repository(cfg)
    crowd_service = CrowdService(
        registry,
        graph_provider,
        crowd_repository,
        report_ttl_minutes=cfg.report_ttl_minutes,
        report_max_age_minutes=cfg.report_max_age_minutes,
        duplicate_window_minutes=cfg.session_duplicate_window_minutes,
    )
    workflow = JourneyWorkflow(
        station_registry=registry,
        station_graph_provider=graph_provider,
        timetable_provider=timetable_provider,
        observation_provider=observation_provider,
        default_fallback_transfer_minutes=cfg.default_fallback_transfer_minutes,
    )
    return ServiceContainer(
        settings=cfg,
        station_registry=registry,
        station_graph_provider=graph_provider,
        timetable_provider=timetable_provider,
        observation_provider=observation_provider,
        crowd_repository=crowd_repository,
        crowd_service=crowd_service,
        workflow=workflow,
    )


def get_container(request: Request) -> ServiceContainer:
    return request.app.state.container


def get_station_registry(request: Request) -> StationRegistryProvider:
    return get_container(request).station_registry


def get_station_graph_provider(request: Request) -> StationGraphProvider:
    return get_container(request).station_graph_provider


def get_timetable_provider(request: Request) -> TimetableProvider:
    return get_container(request).timetable_provider


def get_crowd_service(request: Request) -> CrowdService:
    return get_container(request).crowd_service


def get_workflow(request: Request) -> JourneyWorkflow:
    return get_container(request).workflow
