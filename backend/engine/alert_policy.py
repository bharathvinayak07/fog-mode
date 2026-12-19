from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from backend.models.domain import RiskLevel, require_aware


@dataclass(frozen=True)
class Alert:
    alert_id: str
    journey_id: str
    risk_level: RiskLevel
    message: str
    created_at: datetime


class AlertPolicy:
    """Creates deduplicated alert records; it does not deliver notifications."""

    MESSAGES = {
        RiskLevel.LOW: "Your connection currently appears comfortable.",
        RiskLevel.MODERATE: "Your connection has some delay risk. Keep monitoring.",
        RiskLevel.HIGH: "Your connection is at high risk. Review recovery options.",
        RiskLevel.CRITICAL: "Your connection is at critical risk. Review recovery options now.",
    }

    def __init__(self):
        self._created = {}

    def create(self, journey_id, risk_level, created_at, event_key: Optional[str] = None):
        if not journey_id.strip():
            raise ValueError("journey_id cannot be empty")
        require_aware(created_at, "created_at")
        key = event_key or f"{journey_id}:{risk_level.value}"
        if key in self._created:
            return None
        alert = Alert(key, journey_id, risk_level, self.MESSAGES[risk_level], created_at)
        self._created[key] = alert
        return alert
