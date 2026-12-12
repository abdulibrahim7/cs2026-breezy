"""Deterministic inputs and a small test double for the Pika channel surface."""
import io
import json
from datetime import date
from types import SimpleNamespace
from uuid import uuid4

from contracts import Job
from weather import OpenMeteo

DAY = date(2026, 5, 12)


def job():
    return Job(id=uuid4(), day=DAY, city="Irvine")


def payload(rain=5):
    return {"hourly": {
        "time": [f"{DAY}T{hour+1:02d}:00" for hour in range(8, 18)],
        "relative_humidity_2m": [66, 62, 56, 54, 50, 45, 40, 47, 50, 60],
        "precipitation_probability": [rain]*10,
        "wind_speed_10m": [8]*10}}


def provider(data):
    def fetch(url, timeout):
        return io.BytesIO(json.dumps(data).encode())
    return OpenMeteo(fetch)


class Channel:
    def __init__(self):
        self.events, self.queues = [], {}
        self.n = 0
        self.fail = False

    def basic_publish(self, exchange, routing_key, mandatory, body, properties):
        if self.fail:
            raise ConnectionError("No publisher confirmation")
        self.events.append(("publish", routing_key))
        self.queues.setdefault(routing_key, []).append((properties, body))

    def basic_get(self, queue, auto_ack):
        if not self.queues.get(queue):
            return None, None, None
        self.n += 1
        props, body = self.queues[queue].pop(0)
        return SimpleNamespace(delivery_tag=self.n), props, body

    def basic_ack(self, delivery_tag):
        self.events.append(("ack", delivery_tag))

    def basic_reject(self, delivery_tag, requeue):
        self.events.append(("reject", requeue))
