import unittest
from datetime import datetime
from pathlib import Path

from backend.engine.recovery_engine import recommend_recovery_options
from backend.models.domain import TicketStatus
from backend.services.train_service import load_train_schedules


ROOT = Path(__file__).resolve().parents[1]


class RecoveryEngineTests(unittest.TestCase):
    def setUp(self):
        self.trains = load_train_schedules(ROOT / "data" / "train_schedules_demo.json")
        self.now = datetime.fromisoformat("2026-12-20T13:15:00+05:30")

    def test_finds_later_direct_trains(self):
        plan = recommend_recovery_options(
            self.trains, "BZA", "VZM", self.now,
            platform_access_minutes=5,
            ticket_status=TicketStatus.ALREADY_HELD,
        )
        self.assertEqual([x.option.train_number for x in plan.options], ["12807"])
        self.assertEqual(plan.rejected_count, 1)

    def test_ticket_purchase_time_reduces_reach_probability(self):
        near_train = [{
            "train_number": "NEAR", "origin_code": "BZA", "destination_code": "VZM",
            "departure": "2026-12-18T13:00:00+05:30",
            "arrival": "2026-12-18T18:00:00+05:30", "source": "SIMULATED",
        }]
        near_now = datetime.fromisoformat("2026-12-18T12:50:00+05:30")
        held = recommend_recovery_options(
            near_train, "BZA", "VZM", near_now,
            platform_access_minutes=5,
            ticket_status=TicketStatus.ALREADY_HELD,
        )
        purchase = recommend_recovery_options(
            near_train, "BZA", "VZM", near_now,
            platform_access_minutes=5,
            ticket_status=TicketStatus.NEEDS_PURCHASE,
            ticket_purchase_minutes=20,
        )
        self.assertGreater(
            held.options[0].reach_probability,
            purchase.options[0].reach_probability,
        )

    def test_unknown_ticket_status_is_not_presented_as_certain(self):
        plan = recommend_recovery_options(
            self.trains, "BZA", "VZM", self.now,
            platform_access_minutes=5,
            ticket_status=TicketStatus.UNKNOWN,
        )
        self.assertLess(plan.options[0].overall_success_probability,
                        plan.options[0].reach_probability)
        self.assertIn("unresolved", plan.options[0].explanation)

    def test_filters_wrong_station_and_destination(self):
        plan = recommend_recovery_options(
            self.trains, "MAS", "VZM", self.now,
            platform_access_minutes=5,
            ticket_status=TicketStatus.ALREADY_HELD,
        )
        self.assertEqual(len(plan.options), 0)

    def test_rejects_naive_now(self):
        with self.assertRaises(ValueError):
            recommend_recovery_options(
                self.trains, "BZA", "VZM", datetime(2026, 12, 18, 12),
                platform_access_minutes=5,
            )

    def test_rejects_negative_action_time(self):
        with self.assertRaises(ValueError):
            recommend_recovery_options(
                self.trains, "BZA", "VZM", self.now,
                platform_access_minutes=-1,
            )

    def test_ranks_more_feasible_option_ahead(self):
        candidates = [
            {
                "train_number": "A", "origin_code": "BZA", "destination_code": "VZM",
                "departure": "2026-12-18T12:25:00+05:30",
                "arrival": "2026-12-18T17:00:00+05:30", "source": "SIMULATED",
            },
            {
                "train_number": "B", "origin_code": "BZA", "destination_code": "VZM",
                "departure": "2026-12-18T13:00:00+05:30",
                "arrival": "2026-12-18T18:00:00+05:30", "source": "SIMULATED",
            },
        ]
        rank_now = datetime.fromisoformat("2026-12-18T12:15:00+05:30")
        plan = recommend_recovery_options(
            candidates, "BZA", "VZM", rank_now,
            platform_access_minutes=5,
            ticket_status=TicketStatus.ALREADY_HELD,
        )
        self.assertEqual(plan.options[0].option.train_number, "B")

    def test_limit_is_respected(self):
        plan = recommend_recovery_options(
            self.trains, "BZA", "VZM", self.now,
            platform_access_minutes=1,
            ticket_status=TicketStatus.ALREADY_HELD,
            limit=1,
        )
        self.assertLessEqual(len(plan.options), 1)


if __name__ == "__main__":
    unittest.main()
