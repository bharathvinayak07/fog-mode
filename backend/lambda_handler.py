from __future__ import annotations

import os

from mangum import Mangum


def configure_lambda_environment() -> None:
    """Apply AWS DynamoDB storage defaults when executing inside AWS Lambda."""
    if os.environ.get("AWS_LAMBDA_FUNCTION_NAME"):
        os.environ.setdefault("FOG_MODE_STORAGE_BACKEND", "dynamodb")
        os.environ.setdefault("AWS_REGION", "ap-southeast-2")
        os.environ.setdefault("FOG_MODE_CROWD_TABLE", "FogModeCrowdReports")


configure_lambda_environment()

from backend.api.app import app  # noqa: E402
from backend.config import get_settings  # noqa: E402


def create_lambda_handler() -> Mangum:
    """Create the Mangum ASGI adapter for AWS Lambda."""
    cfg = get_settings()
    return Mangum(app, api_gateway_base_path=cfg.api_gateway_base_path)


handler = create_lambda_handler()
