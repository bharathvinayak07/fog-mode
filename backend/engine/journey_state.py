from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from backend.models.domain import JourneyStatus, RiskLevel, require_aware


@dataclass(frozen=True)
class JourneyDecision:
    previous_status: JourneyStatus
    current_status: JourneyStatus
    risk_level: RiskLevel
    risk_probability: float
    should_alert: bool
    alert_key: Optional[str]
    reason: str


class JourneyStateEngine:
    """In-memory journey state machine with hysteresis and alert deduplication."""

    def __init__(self, at_risk_enter=0.10, at_risk_exit=0.06,
                 critical_enter=0.60, critical_exit=0.45):
        values = (at_risk_enter, at_risk_exit, critical_enter, critical_exit)
        if any(not 0 <= x <= 1 for x in values):
            raise ValueError("Thresholds must be between 0 and 1")
        if at_risk_exit >= at_risk_enter:
            raise ValueError("at_risk_exit must be lower than at_risk_enter")
        if critical_exit >= critical_enter:
            raise ValueError("critical_exit must be lower than critical_enter")
        if critical_enter <= at_risk_enter:
            raise ValueError("critical_enter must exceed at_risk_enter")
        self.at_risk_enter = at_risk_enter
        self.at_risk_exit = at_risk_exit
        self.critical_enter = critical_enter
        self.critical_exit = critical_exit
        self._states = {}
        self._alerted_bands = set()

    def evaluate(self, journey_id, risk_probability, risk_level, evaluated_at,
                 data_is_fresh=True):
        if not journey_id.strip():
            raise ValueError("journey_id cannot be empty")
        require_aware(evaluated_at, "evaluated_at")
        if not 0 <= risk_probability <= 1:
            raise ValueError("risk_probability must be between 0 and 1")

        previous = self._states.get(journey_id, JourneyStatus.MONITORING)
        if previous in {JourneyStatus.COMPLETED, JourneyStatus.MISSED}:
            return JourneyDecision(previous, previous, risk_level, risk_probability,
                                   False, None, "Journey is terminal.")
        if not data_is_fresh:
            return JourneyDecision(previous, previous, risk_level, risk_probability,
                                   False, None, "Data is stale; state held and alert suppressed.")

        current = previous
        if risk_probability >= self.critical_enter:
            current = JourneyStatus.AT_RISK
            reason = "Critical risk threshold crossed."
        elif previous == JourneyStatus.AT_RISK and risk_probability >= self.at_risk_exit:
            current = JourneyStatus.AT_RISK
            reason = "Hysteresis holds AT_RISK until risk falls below exit threshold."
        elif risk_probability >= self.at_risk_enter:
            current = JourneyStatus.AT_RISK
            reason = "At-risk threshold crossed."
        else:
            current = JourneyStatus.MONITORING
            reason = "Risk is below the at-risk threshold."

        self._states[journey_id] = current
        should_alert = False
        alert_key = None

        if current == JourneyStatus.AT_RISK:
            band = "CRITICAL" if risk_probability >= self.critical_enter else "AT_RISK"
            key = (journey_id, band)
            if key not in self._alerted_bands:
                should_alert = True
                alert_key = f"{journey_id}:{band}"
                self._alerted_bands.add(key)

        return JourneyDecision(previous, current, risk_level, risk_probability,
                               should_alert, alert_key, reason)

    def mark_missed(self, journey_id, evaluated_at):
        require_aware(evaluated_at, "evaluated_at")
        previous = self._states.get(journey_id, JourneyStatus.MONITORING)
        self._states[journey_id] = JourneyStatus.MISSED
        return JourneyDecision(previous, JourneyStatus.MISSED, RiskLevel.CRITICAL,
                               1.0, True, f"{journey_id}:MISSED",
                               "Connection confirmed missed.")

    def mark_recovering(self, journey_id, evaluated_at):
        require_aware(evaluated_at, "evaluated_at")
        previous = self._states.get(journey_id, JourneyStatus.MONITORING)
        if previous not in {JourneyStatus.MISSED, JourneyStatus.AT_RISK}:
            raise ValueError("Only missed or at-risk journeys can enter recovery.")
        self._states[journey_id] = JourneyStatus.RECOVERING
        return JourneyDecision(previous, JourneyStatus.RECOVERING, RiskLevel.CRITICAL,
                               1.0, False, None, "Journey entered recovery.")

    def mark_completed(self, journey_id, evaluated_at):
        require_aware(evaluated_at, "evaluated_at")
        previous = self._states.get(journey_id, JourneyStatus.MONITORING)
        self._states[journey_id] = JourneyStatus.COMPLETED
        return JourneyDecision(previous, JourneyStatus.COMPLETED, RiskLevel.LOW,
                               0.0, False, None, "Journey completed.")
