import unittest
from datetime import datetime, timezone
from backend.engine.journey_state import JourneyStateEngine
from backend.engine.alert_policy import AlertPolicy
from backend.models.domain import JourneyStatus, RiskLevel


class JourneyStateTests(unittest.TestCase):
    def setUp(self):
        self.engine = JourneyStateEngine()
        self.now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)

    def test_low_risk_stays_monitoring(self):
        r = self.engine.evaluate("J1", .03, RiskLevel.LOW, self.now)
        self.assertEqual(r.current_status, JourneyStatus.MONITORING)
        self.assertFalse(r.should_alert)

    def test_enter_at_risk_emits_one_alert(self):
        r = self.engine.evaluate("J1", .2, RiskLevel.MODERATE, self.now)
        self.assertEqual(r.current_status, JourneyStatus.AT_RISK)
        self.assertTrue(r.should_alert)

    def test_repeated_updates_do_not_repeat_alert(self):
        self.engine.evaluate("J1", .2, RiskLevel.MODERATE, self.now)
        r = self.engine.evaluate("J1", .25, RiskLevel.MODERATE, self.now)
        self.assertFalse(r.should_alert)

    def test_hysteresis_prevents_flapping(self):
        self.engine.evaluate("J1", .2, RiskLevel.MODERATE, self.now)
        r = self.engine.evaluate("J1", .08, RiskLevel.LOW, self.now)
        self.assertEqual(r.current_status, JourneyStatus.AT_RISK)
        r = self.engine.evaluate("J1", .04, RiskLevel.LOW, self.now)
        self.assertEqual(r.current_status, JourneyStatus.MONITORING)

    def test_stale_data_holds_state_and_suppresses_alert(self):
        self.engine.evaluate("J1", .2, RiskLevel.MODERATE, self.now)
        r = self.engine.evaluate("J1", .9, RiskLevel.CRITICAL, self.now, data_is_fresh=False)
        self.assertEqual(r.current_status, JourneyStatus.AT_RISK)
        self.assertFalse(r.should_alert)

    def test_missed_can_transition_to_recovery(self):
        self.engine.mark_missed("J1", self.now)
        r = self.engine.mark_recovering("J1", self.now)
        self.assertEqual(r.current_status, JourneyStatus.RECOVERING)

    def test_completed_is_terminal(self):
        self.engine.mark_completed("J1", self.now)
        r = self.engine.evaluate("J1", .9, RiskLevel.CRITICAL, self.now)
        self.assertEqual(r.current_status, JourneyStatus.COMPLETED)
        self.assertFalse(r.should_alert)

    def test_invalid_probability_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.evaluate("J1", 1.2, RiskLevel.CRITICAL, self.now)

    def test_naive_time_rejected(self):
        with self.assertRaises(ValueError):
            self.engine.evaluate("J1", .2, RiskLevel.MODERATE, datetime(2026, 12, 18))


class AlertPolicyTests(unittest.TestCase):
    def test_same_event_key_is_deduplicated(self):
        policy = AlertPolicy()
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        self.assertIsNotNone(policy.create("J1", RiskLevel.HIGH, now, "J1:HIGH:1"))
        self.assertIsNone(policy.create("J1", RiskLevel.HIGH, now, "J1:HIGH:1"))

    def test_distinct_event_keys_create_distinct_alerts(self):
        policy = AlertPolicy()
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        a = policy.create("J1", RiskLevel.HIGH, now, "J1:HIGH:1")
        b = policy.create("J1", RiskLevel.CRITICAL, now, "J1:CRITICAL:2")
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)


if __name__ == "__main__":
    unittest.main()
