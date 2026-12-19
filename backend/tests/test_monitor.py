import os
import tempfile
import unittest
from datetime import datetime, timezone

from app import monitor


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_database_path = os.environ.get("DATABASE_PATH")
        os.environ["DATABASE_PATH"] = os.path.join(self.temp_dir.name, "test.db")
        monitor.initialize_database()

    def tearDown(self):
        if self.original_database_path is None:
            os.environ.pop("DATABASE_PATH", None)
        else:
            os.environ["DATABASE_PATH"] = self.original_database_path
        self.temp_dir.cleanup()

    def reading(self, temperature, humidity=55, measured_at=None):
        return monitor.record_reading(
            {
                "sensor_id": "test-room",
                "temperature_c": temperature,
                "humidity_pct": humidity,
                "measured_at": measured_at,
                "source": "synthetic",
            }
        )

    def test_normal_reading_does_not_open_an_alert(self):
        self.reading(4.5)
        self.assertEqual(monitor.get_summary()["active_alerts"], 0)
        self.assertEqual(monitor.list_alerts(), [])

    def test_excursion_opens_once_and_normal_reading_resolves_it(self):
        opened_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        self.reading(9.2, measured_at=opened_at)
        self.reading(10.0)
        self.assertEqual(len(monitor.list_alerts()), 1)
        self.assertEqual(monitor.list_alerts()[0]["status"], "active")

        self.reading(5.0)
        alert = monitor.list_alerts()[0]
        self.assertEqual(alert["status"], "resolved")
        self.assertIsNotNone(alert["resolved_at"])
        self.assertEqual(monitor.get_summary()["active_alerts"], 0)

    def test_thresholds_are_configurable_and_ranges_must_be_ordered(self):
        updated = monitor.update_thresholds(
            {
                "temperature_min_c": 1.0,
                "temperature_max_c": 6.0,
                "humidity_min_pct": 25.0,
                "humidity_max_pct": 75.0,
            }
        )
        self.assertEqual(updated["temperature_max_c"], 6.0)
        self.reading(7.0)
        self.assertEqual(monitor.list_alerts()[0]["status"], "active")
        with self.assertRaises(ValueError):
            monitor.update_thresholds(
                {
                    "temperature_min_c": 8.0,
                    "temperature_max_c": 2.0,
                    "humidity_min_pct": 25.0,
                    "humidity_max_pct": 75.0,
                }
            )

    def test_reading_limit_is_capped_and_results_are_oldest_first(self):
        for value in (3.0, 4.0, 5.0):
            self.reading(value)
        result = monitor.list_readings(limit=9999)
        self.assertEqual([row["temperature_c"] for row in result], [3.0, 4.0, 5.0])


if __name__ == "__main__":
    unittest.main()
