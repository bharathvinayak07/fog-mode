import unittest
from datetime import datetime, timedelta
from pathlib import Path

from backend.config import get_settings
from backend.models.domain import (
    DataAvailability,
    DataSource,
    Journey,
    TicketContext,
    TicketStatus,
    TrainLeg,
    TrainObservation,
)
from backend.providers.observation_stub import UnavailableLiveObservationProvider
from backend.providers.station_json import JsonStationGraphProvider, JsonStationRegistryProvider
from backend.providers.timetable_json import JsonTimetableProvider
from backend.services.journey_workflow import JourneyWorkflow
from backend.services.station_service import load_station_data
from backend.services.train_service import load_train_schedules


ROOT = Path(__file__).resolve().parents[1]


class JourneyWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.fromisoformat("2026-12-20T11:30:00+05:30")
        self.legs = (
            TrainLeg(
                "12671", "MAS", "BZA",
                datetime.fromisoformat("2026-12-20T06:00:00+05:30"),
                datetime.fromisoformat("2026-12-20T12:00:00+05:30"),
            ),
            TrainLeg(
                "12805", "BZA", "VZM",
                datetime.fromisoformat("2026-12-20T13:00:00+05:30"),
                datetime.fromisoformat("2026-12-20T18:00:00+05:30"),
            ),
        )
        self.journey = Journey(
            journey_id="J-DEMO-1", passenger_ref="P-DEMO",
            origin_code="MAS", destination_code="VZM", legs=self.legs,
            interchange_code="BZA", created_at=self.now,
        )
        self.station = load_station_data(ROOT / "data" / "stations" / "bza_demo.json")
        self.trains = load_train_schedules(ROOT / "data" / "train_schedules_demo.json")

        settings = get_settings(ROOT)
        self.registry = JsonStationRegistryProvider(settings.station_registry_path)
        self.graph_provider = JsonStationGraphProvider(self.registry, settings.station_graphs_dir)
        self.timetable_provider = JsonTimetableProvider(settings.train_schedules_path)
        self.obs_provider = UnavailableLiveObservationProvider()

    def _provider_workflow(self) -> JourneyWorkflow:
        return JourneyWorkflow(
            station_registry=self.registry,
            station_graph_provider=self.graph_provider,
            timetable_provider=self.timetable_provider,
            observation_provider=self.obs_provider,
            default_fallback_transfer_minutes=15.0,
        )

    def test_end_to_end_comfortable_connection(self):
        workflow = JourneyWorkflow()
        result = workflow.evaluate(
            self.journey, self.now, self.station,
            "PLATFORM_1", "PLATFORM_5", [],
            self.trains, data_is_fresh=True, simulations=2000, seed=7,
            ticket_context=TicketContext(alternative_ticket_status=TicketStatus.UNKNOWN),
        )
        self.assertEqual(result.journey_id, "J-DEMO-1")
        self.assertEqual(result.arrival_prediction.event_type, "ARRIVAL")
        self.assertEqual(result.departure_prediction.event_type, "DEPARTURE")
        self.assertGreater(result.transfer["estimated_transfer_minutes"], 0)
        self.assertIn(result.connection_risk.risk_level.value, {"LOW", "MODERATE", "HIGH", "CRITICAL"})
        self.assertIsNotNone(result.state_decision)
        self.assertIn("heuristic", result.data_notice)

    def test_at_risk_workflow_includes_recovery_suggestions(self):
        workflow = JourneyWorkflow()
        delayed_arrival = TrainObservation(
            train_number="12671", station_code="BZA", event_type="ARRIVAL",
            predicted_time=self.legs[0].scheduled_arrival + timedelta(minutes=55),
            observed_at=self.now, source=DataSource.SIMULATED,
            delay_minutes=55, confidence=0.9,
        )
        result = workflow.evaluate(
            self.journey, self.now, self.station,
            "PLATFORM_1", "PLATFORM_5", [],
            self.trains,
            incoming_arrival_observation=delayed_arrival,
            data_is_fresh=True, simulations=3000, seed=11,
            ticket_context=TicketContext(alternative_ticket_status=TicketStatus.ALREADY_HELD),
        )
        self.assertEqual(result.state_decision.current_status.value, "AT_RISK")
        self.assertIsNotNone(result.recovery_plan)
        self.assertTrue(result.state_decision.should_alert)

    def test_stale_data_suppresses_alert(self):
        workflow = JourneyWorkflow()
        delayed_arrival = TrainObservation(
            train_number="12671", station_code="BZA", event_type="ARRIVAL",
            predicted_time=self.legs[0].scheduled_arrival + timedelta(minutes=55),
            observed_at=self.now, source=DataSource.SIMULATED,
            delay_minutes=55, confidence=0.9,
        )
        result = workflow.evaluate(
            self.journey, self.now, self.station,
            "PLATFORM_1", "PLATFORM_5", [],
            self.trains,
            incoming_arrival_observation=delayed_arrival,
            data_is_fresh=False, simulations=1000, seed=11,
        )
        self.assertFalse(result.state_decision.should_alert)
        self.assertIsNone(result.alert)

    def test_wrong_station_graph_is_rejected(self):
        workflow = JourneyWorkflow()
        wrong = dict(self.station)
        wrong["station_code"] = "MAS"
        with self.assertRaises(ValueError):
            workflow.evaluate(
                self.journey, self.now, wrong,
                "PLATFORM_1", "PLATFORM_5", [],
                self.trains, data_is_fresh=True, simulations=1000,
            )

    def test_naive_time_is_rejected(self):
        workflow = JourneyWorkflow()
        with self.assertRaises(ValueError):
            workflow.evaluate(
                self.journey, datetime(2026, 12, 18, 11, 30), self.station,
                "PLATFORM_1", "PLATFORM_5", [],
                self.trains, data_is_fresh=True,
            )

    def test_provider_backed_workflow_processes_two_different_interchanges(self):
        workflow = self._provider_workflow()

        bza_result = workflow.evaluate(
            self.journey,
            self.now,
            start_platform_zone="PLATFORM_1",
            destination_platform_zone="PLATFORM_5",
            data_is_fresh=True,
            simulations=2000,
            seed=7,
        )

        mas_legs = (
            TrainLeg(
                "12840", "VZM", "MAS",
                datetime.fromisoformat("2026-12-20T05:30:00+05:30"),
                datetime.fromisoformat("2026-12-20T11:15:00+05:30"),
            ),
            TrainLeg(
                "12712", "MAS", "BZA",
                datetime.fromisoformat("2026-12-20T12:15:00+05:30"),
                datetime.fromisoformat("2026-12-20T18:15:00+05:30"),
            ),
        )
        mas_journey = Journey(
            journey_id="J-MAS-1", passenger_ref="P-DEMO",
            origin_code="VZM", destination_code="BZA",
            legs=mas_legs, interchange_code="MAS", created_at=self.now,
        )
        mas_result = workflow.evaluate(
            mas_journey,
            datetime.fromisoformat("2026-12-20T10:45:00+05:30"),
            start_platform_zone="PLATFORM_1",
            destination_platform_zone="PLATFORM_5",
            data_is_fresh=True,
            simulations=2000,
            seed=7,
        )

        self.assertEqual(bza_result.transfer["station_code"], "BZA")
        self.assertEqual(mas_result.transfer["station_code"], "MAS")
        self.assertNotEqual(bza_result.transfer["zones"], mas_result.transfer["zones"])
        self.assertEqual(bza_result.transfer["base_walk_minutes"], 7.5)
        self.assertEqual(mas_result.transfer["base_walk_minutes"], 10.0)
        self.assertEqual(bza_result.data_availability["timetable"], DataAvailability.SIMULATED.value)
        self.assertEqual(mas_result.data_availability["timetable"], DataAvailability.SIMULATED.value)
        self.assertEqual(bza_result.data_availability["incoming_observation"], DataAvailability.UNAVAILABLE.value)

    def test_unknown_station_layout_uses_conservative_fallback_and_reduces_confidence(self):
        workflow = self._provider_workflow()
        vzm_legs = (
            TrainLeg(
                "12842", "MAS", "VZM",
                datetime.fromisoformat("2026-12-20T08:00:00+05:30"),
                datetime.fromisoformat("2026-12-20T12:50:00+05:30"),
            ),
            TrainLeg(
                "12742", "VZM", "BZA",
                datetime.fromisoformat("2026-12-20T13:50:00+05:30"),
                datetime.fromisoformat("2026-12-20T19:50:00+05:30"),
            ),
        )
        vzm_journey = Journey(
            journey_id="J-VZM-UNKNOWN", passenger_ref="P-DEMO",
            origin_code="MAS", destination_code="BZA",
            legs=vzm_legs, interchange_code="VZM", created_at=self.now,
        )

        unknown_res = workflow.evaluate(
            vzm_journey, self.now, data_is_fresh=True, simulations=2000, seed=7
        )
        known_res = workflow.evaluate(
            self.journey,
            self.now,
            start_platform_zone="PLATFORM_1",
            destination_platform_zone="PLATFORM_5",
            data_is_fresh=True,
            simulations=2000,
            seed=7,
        )

        self.assertEqual(unknown_res.transfer["layout_availability"], "UNKNOWN")
        self.assertEqual(unknown_res.transfer["confidence"], 0.0)
        self.assertEqual(unknown_res.transfer["estimation_basis"], "ESTIMATED")
        self.assertFalse(unknown_res.transfer["is_verified_route"])
        self.assertEqual(unknown_res.transfer["estimated_transfer_minutes"], 15.0)
        self.assertEqual(unknown_res.transfer["zones"], [])
        self.assertIn("not measured", unknown_res.transfer["notice"].lower())
        self.assertLess(unknown_res.connection_risk.confidence, known_res.connection_risk.confidence)
        self.assertTrue(any("UNKNOWN" in w for w in unknown_res.warnings))

    def test_risk_probability_and_confidence_remain_separate(self):
        workflow = self._provider_workflow()
        comfortable_legs = (
            TrainLeg(
                "12842", "MAS", "VZM",
                datetime.fromisoformat("2026-12-20T08:00:00+05:30"),
                datetime.fromisoformat("2026-12-20T12:50:00+05:30"),
            ),
            TrainLeg(
                "12742", "VZM", "BZA",
                datetime.fromisoformat("2026-12-20T13:50:00+05:30"),
                datetime.fromisoformat("2026-12-20T19:50:00+05:30"),
            ),
        )
        tight_legs = (
            TrainLeg(
                "12842", "MAS", "VZM",
                datetime.fromisoformat("2026-12-20T08:00:00+05:30"),
                datetime.fromisoformat("2026-12-20T12:50:00+05:30"),
            ),
            TrainLeg(
                "CUSTOM_TIGHT", "VZM", "BZA",
                datetime.fromisoformat("2026-12-20T12:55:00+05:30"),
                datetime.fromisoformat("2026-12-20T18:55:00+05:30"),
            ),
        )
        comfortable = workflow.evaluate(
            Journey("J-VZM-C", "P", "MAS", "BZA", comfortable_legs, "VZM", created_at=self.now),
            self.now, simulations=2000, seed=7,
        )
        tight = workflow.evaluate(
            Journey("J-VZM-T", "P", "MAS", "BZA", tight_legs, "VZM", created_at=self.now),
            self.now, simulations=2000, seed=7,
        )
        self.assertGreater(tight.connection_risk.miss_probability, 0.8)
        self.assertLess(comfortable.connection_risk.miss_probability, 0.1)
        self.assertEqual(tight.connection_risk.confidence, comfortable.connection_risk.confidence)

    def test_timetable_endpoint_mismatch_and_caller_observation_provenance(self):
        workflow = self._provider_workflow()
        bad_legs = (
            TrainLeg(
                "12671", "VZM", "BZA",
                datetime.fromisoformat("2026-12-20T06:00:00+05:30"),
                datetime.fromisoformat("2026-12-20T12:00:00+05:30"),
            ),
            self.legs[1],
        )
        bad_journey = Journey("J-BAD", "P", "VZM", "VZM", bad_legs, "BZA", created_at=self.now)
        with self.assertRaises(ValueError):
            workflow.evaluate(
                bad_journey, self.now,
                start_platform_zone="PLATFORM_1", destination_platform_zone="PLATFORM_5",
            )

        obs = TrainObservation(
            train_number="12671", station_code="BZA", event_type="ARRIVAL",
            predicted_time=self.legs[0].scheduled_arrival + timedelta(minutes=10),
            observed_at=self.now, source=DataSource.SIMULATED, delay_minutes=10, confidence=0.85,
        )
        res = workflow.evaluate(
            self.journey, self.now,
            start_platform_zone="PLATFORM_1", destination_platform_zone="PLATFORM_5",
            incoming_arrival_observation=obs,
            simulations=1000, seed=7,
        )
        self.assertEqual(res.data_availability["incoming_observation"], DataAvailability.SIMULATED.value)
        self.assertEqual(res.data_availability["connecting_observation"], DataAvailability.UNAVAILABLE.value)


if __name__ == "__main__":
    unittest.main()
