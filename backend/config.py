from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


DEFAULT_ROOT = Path(__file__).resolve().parents[1]
VALID_STORAGE_BACKENDS = {"memory", "dynamodb"}


@dataclass(frozen=True)
class Settings:
    """Central runtime configuration for Fog Mode services and providers."""

    project_root: Path
    data_dir: Path
    frontend_dir: Path
    station_registry_path: Path
    station_graphs_dir: Path
    train_schedules_path: Path
    report_ttl_minutes: int = 45
    report_max_age_minutes: int = 10
    session_duplicate_window_minutes: int = 3
    default_fallback_transfer_minutes: float = 15.0
    api_version: str = "2.0.0-alpha"
    storage_backend: str = "memory"
    aws_region: str = "ap-southeast-2"
    crowd_table_name: str = "FogModeCrowdReports"
    api_gateway_base_path: str = "/"

    def __post_init__(self) -> None:
        backend = self.storage_backend.strip().lower()
        if backend not in VALID_STORAGE_BACKENDS:
            raise ValueError(
                f"Unsupported FOG_MODE_STORAGE_BACKEND '{self.storage_backend}'. "
                f"Expected one of: {sorted(VALID_STORAGE_BACKENDS)}."
            )
        object.__setattr__(self, "storage_backend", backend)
        if not self.aws_region.strip():
            raise ValueError("AWS_REGION cannot be empty.")
        if not self.crowd_table_name.strip():
            raise ValueError("FOG_MODE_CROWD_TABLE cannot be empty.")


def get_settings(project_root: Optional[Path] = None) -> Settings:
    """Build settings from defaults with optional environment overrides."""
    env_root = os.environ.get("FOG_MODE_PROJECT_ROOT")
    root = Path(project_root) if project_root else (Path(env_root) if env_root else DEFAULT_ROOT)
    data_dir = Path(os.environ.get("FOG_MODE_DATA_DIR", str(root / "data")))
    frontend_dir = Path(os.environ.get("FOG_MODE_FRONTEND_DIR", str(root / "frontend")))
    registry_path = Path(
        os.environ.get(
            "FOG_MODE_REGISTRY_PATH",
            str(data_dir / "stations_registry_demo.json"),
        )
    )
    graphs_dir = Path(
        os.environ.get("FOG_MODE_GRAPHS_DIR", str(data_dir / "stations"))
    )
    schedules_path = Path(
        os.environ.get(
            "FOG_MODE_SCHEDULES_PATH",
            str(data_dir / "train_schedules_demo.json"),
        )
    )
    storage_backend = os.environ.get("FOG_MODE_STORAGE_BACKEND", "memory")
    aws_region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "ap-southeast-2"
    crowd_table_name = os.environ.get("FOG_MODE_CROWD_TABLE", "FogModeCrowdReports")
    api_gateway_base_path = os.environ.get("FOG_MODE_API_GATEWAY_BASE_PATH", "/") or "/"

    return Settings(
        project_root=root,
        data_dir=data_dir,
        frontend_dir=frontend_dir,
        station_registry_path=registry_path,
        station_graphs_dir=graphs_dir,
        train_schedules_path=schedules_path,
        storage_backend=storage_backend,
        aws_region=aws_region,
        crowd_table_name=crowd_table_name,
        api_gateway_base_path=api_gateway_base_path,
    )
