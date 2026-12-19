from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Settings:
    """Central runtime configuration for Fog Mode services and providers."""

    project_root: Path
    data_dir: Path
    station_registry_path: Path
    station_graphs_dir: Path
    train_schedules_path: Path
    report_ttl_minutes: int = 45
    report_max_age_minutes: int = 10
    session_duplicate_window_minutes: int = 3
    default_fallback_transfer_minutes: float = 15.0
    api_version: str = "2.0.0-alpha"


def get_settings(project_root: Optional[Path] = None) -> Settings:
    """Build settings from defaults with optional environment overrides."""
    root = Path(project_root) if project_root else DEFAULT_ROOT
    data_dir = Path(os.environ.get("FOG_MODE_DATA_DIR", str(root / "data")))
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
    return Settings(
        project_root=root,
        data_dir=data_dir,
        station_registry_path=registry_path,
        station_graphs_dir=graphs_dir,
        train_schedules_path=schedules_path,
    )
