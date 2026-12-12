"""Real API, SQLite, relay and consumer. Replace only AMQP I/O and network weather."""
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient

from api import create_app
from broker import ForecastConsumer, Relay
from contracts import Reply
from planner import Planner
from store import JobStore
from tests.fixtures import Channel, payload, provider


class LaundryJourney(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "test.sqlite"
        self.client = TestClient(create_app(self.path, online=False))
        self.addCleanup(self.client.close)
        self.store = JobStore(self.path)
        self.relay = Relay(self.store)
        self.ch = Channel()

    def submit(self, preference="driest"):
        response = self.client.post("/api/plans", json={"city": "Irvine", "preference": preference})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["status"], "queued")
        url = response.headers["location"]
        self.assertEqual(url, response.json()["url"])
        tomorrow = datetime.now(ZoneInfo("America/Los_Angeles")).date()+timedelta(days=1)
        self.assertEqual(response.json()["day"], tomorrow.isoformat())
        return url, response.json()["day"]

    def run_worker(self, day, rain=5):
        data = payload(rain)
        data["hourly"]["time"] = [f"{day}T{hour+1:02d}:00" for hour in range(8, 18)]
        worker = ForecastConsumer(Planner(provider(data)))
        self.assertTrue(worker.take(self.ch))
        self.relay.step(self.ch)

    def test_queued_to_completed_and_persistent(self):
        self.assertIn("Breezy", self.client.get("/").text)
        url, day = self.submit()
        self.relay.step(self.ch)
        self.assertEqual(self.client.get(url).json()["status"], "queued")
        self.run_worker(day)
        with TestClient(create_app(self.path, online=False)) as fresh:
            result = fresh.get(url).json()
            self.assertEqual((result["status"], result["start"]), ("completed", 13))
            self.assertEqual(len(result["hours"]), 10)

    def test_unavailable_broker_keeps_outbox_for_restart(self):
        url, day = self.submit("earliest")
        self.ch.fail = True
        with self.assertRaises(ConnectionError):
            self.relay.step(self.ch)
        self.assertEqual(len(self.store.pending()), 1)
        self.ch.fail = False
        self.relay = Relay(JobStore(self.path))
        self.relay.step(self.ch)
        self.assertFalse(self.store.pending())
        self.run_worker(day)
        self.assertEqual(self.client.get(url).json()["start"], 8)

    def test_all_rain_is_different_from_provider_failure(self):
        url, day = self.submit()
        self.relay.step(self.ch)
        self.run_worker(day, 95)
        result = self.client.get(url).json()
        self.assertEqual((result["status"], result["start"]), ("completed", None))
        other, _ = self.submit()
        self.relay.step(self.ch)
        ForecastConsumer(Planner(provider({}))).take(self.ch)
        self.relay.step(self.ch)
        self.assertEqual(self.client.get(other).json()["status"], "failed")

    def test_duplicate_cannot_replace_a_completed_plan(self):
        url, day = self.submit()
        self.relay.step(self.ch)
        self.run_worker(day)
        result = self.client.get(url).json()
        self.assertFalse(self.store.finish(Reply(id=result["id"], status="failed", error="late")))
        self.assertEqual(self.client.get(url).json(), result)

    def test_bad_input_and_missing_job(self):
        for form in ({"city": "Unknown"}, {"city": "Boston", "preference": "invalid"}):
            self.assertEqual(self.client.post("/api/plans", json=form).status_code, 422)
        self.assertFalse(self.store.pending())
        self.assertEqual(self.client.get(f"/api/plans/{uuid4()}").status_code, 404)
