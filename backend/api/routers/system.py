from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from backend.api.dependencies import ServiceContainer, get_container

router = APIRouter(tags=["system"])


@router.get("/", include_in_schema=False)
def passenger_dashboard(container: ServiceContainer = Depends(get_container)):
    index_path = container.settings.project_root / "frontend" / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {
        "service": "fog-mode-api",
        "version": container.settings.api_version,
        "dashboard_status": "PENDING_MILESTONE_5",
        "docs_url": "/docs",
    }


@router.get("/health")
def health(container: ServiceContainer = Depends(get_container)):
    return {
        "status": "ok",
        "service": "fog-mode-api",
        "version": container.settings.api_version,
        "registered_stations": len(container.station_registry.list_stations()),
        "timetable_availability": container.timetable_provider.get_availability().value,
        "live_feed_availability": container.observation_provider.get_availability().value,
    }


@router.get("/demo")
def demo():
    return {
        "journey_id": "J-DEMO-1",
        "origin_code": "MAS",
        "interchange_code": "BZA",
        "destination_code": "VZM",
        "incoming_train": "12671",
        "connecting_train": "12805",
        "provenance": "SIMULATED",
        "note": "All timetable and station data are simulated.",
        "supported_demo_corridors": [
            {
                "journey_id": "J-DEMO-1",
                "origin_code": "MAS",
                "interchange_code": "BZA",
                "destination_code": "VZM",
                "incoming_train": "12671",
                "connecting_train": "12805",
                "interchange_layout_availability": "SIMULATED",
                "provenance": "SIMULATED",
            },
            {
                "journey_id": "J-DEMO-MAS-1",
                "origin_code": "VZM",
                "interchange_code": "MAS",
                "destination_code": "BZA",
                "incoming_train": "12840",
                "connecting_train": "12712",
                "interchange_layout_availability": "SIMULATED",
                "provenance": "SIMULATED",
            },
            {
                "journey_id": "J-DEMO-VZM-UNKNOWN",
                "origin_code": "MAS",
                "interchange_code": "VZM",
                "destination_code": "BZA",
                "incoming_train": "12842",
                "connecting_train": "12742",
                "interchange_layout_availability": "UNKNOWN",
                "provenance": "SIMULATED",
            },
        ],
    }
