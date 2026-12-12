"""Shared AMQP transport. The API relay and worker each own their own connection."""
import logging
import os
import sqlite3
from abc import ABC, abstractmethod
from contextlib import contextmanager

import pika
from pydantic import ValidationError

from contracts import Job, Reply

LOG = logging.getLogger("breezy.broker")
PREFIX = os.getenv("QUEUE_PREFIX", "breezy.v1")
REQUESTS = PREFIX + ".requests"
RESULTS = PREFIX + ".results"


@contextmanager
def channel():
    params = pika.URLParameters(os.getenv("AMQP_URL", "amqp://guest:guest@127.0.0.1:5672/%2F"))
    params.blocked_connection_timeout = 10
    params.socket_timeout = 5
    connection = pika.BlockingConnection(params)
    try:
        ch = connection.channel()
        for queue in (REQUESTS, RESULTS):
            ch.queue_declare(queue=queue, durable=True)
        ch.confirm_delivery()
        yield ch
    finally:
        if connection.is_open:
            connection.close()


def publish(ch, queue, model):
    # In confirm mode, failure raises. Never remove or acknowledge work before this returns.
    ch.basic_publish(exchange="", routing_key=queue, mandatory=True,
                     body=model.model_dump_json().encode(),
                     properties=pika.BasicProperties(delivery_mode=2, content_type="application/json",
                                                     correlation_id=str(model.id)))
    LOG.info("Published %s to %s", model.id, queue)


class Consumer(ABC):
    """Template Method. The two subclasses supply queue, schema and useful work."""
    def take(self, ch):
        delivery, props, body = ch.basic_get(queue=self.queue, auto_ack=False)
        if delivery is None:
            return False
        try:
            message = self.model.model_validate_json(body)
        except ValidationError:
            LOG.warning("Rejecting invalid JSON or schema on %s", self.queue)
            ch.basic_reject(delivery_tag=delivery.delivery_tag, requeue=False)
            return True
        if props.correlation_id != str(message.id):
            LOG.warning("Rejecting mismatched correlation ID on %s", self.queue)
            ch.basic_reject(delivery_tag=delivery.delivery_tag, requeue=False)
            return True
        self.handle(ch, message)  # A raised error leaves this delivery unacknowledged.
        ch.basic_ack(delivery_tag=delivery.delivery_tag)
        return True

    @abstractmethod
    def handle(self, ch, message): ...


class ForecastConsumer(Consumer):
    queue, model = REQUESTS, Job

    def __init__(self, planner):
        self.planner = planner

    def handle(self, ch, message):
        reply = self.planner.plan(message)
        publish(ch, RESULTS, reply)


class ResultConsumer(Consumer):
    queue, model = RESULTS, Reply

    def __init__(self, store):
        self.store = store

    def handle(self, ch, message):
        applied = self.store.finish(message)
        LOG.info("Result %s for %s", "stored" if applied else "ignored", message.id)


class Relay:
    """Runs on the API side. Send a batch, then drain one reply per pass."""
    def __init__(self, store):
        self.store = store
        self.results = ResultConsumer(store)

    def step(self, ch):
        pending = self.store.pending()
        for job in pending:
            publish(ch, REQUESTS, job)
            self.store.sent(job.id)
        return self.results.take(ch) or bool(pending)


def serve(step, stop):
    """Small demo workload. Polling keeps shutdown and reconnect logic explicit."""
    logging.getLogger("pika").setLevel(logging.CRITICAL)
    while not stop.is_set():
        try:
            with channel() as ch:
                LOG.info("Connected to RabbitMQ for %s", PREFIX)
                while not stop.is_set():
                    if not step(ch):
                        stop.wait(0.3)
        except (pika.exceptions.AMQPError, OSError, sqlite3.OperationalError) as exc:
            LOG.warning("Transport or storage unavailable (%s). Retrying.", type(exc).__name__)
            stop.wait(2)
