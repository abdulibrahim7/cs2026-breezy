import io
import json
import unittest
from datetime import timedelta
from unittest.mock import Mock

from pydantic import ValidationError

from broker import ForecastConsumer, REQUESTS, RESULTS, publish
from contracts import Hour, Reply
from docs.before import prototype
from planner import ELIGIBLE, Planner, select_start
from tests.fixtures import Channel, DAY, job, payload, provider
from weather import CachedForecast, ForecastError, RetryingForecast, TemporaryFailure


def block(rain=5, humidity=60, wind=0):
    return [Hour(hour=i, rain=rain, humidity=humidity, wind=wind) for i in range(8, 11)]


class RuleTests(unittest.TestCase):
    def test_one_wet_hour_rejects_whole_block(self):
        group = block()
        self.assertTrue(ELIGIBLE(group))
        group[1].rain = 30
        self.assertFalse(ELIGIBLE(group))

    def test_composite_boundary(self):
        self.assertTrue(ELIGIBLE(block(humidity=69)))
        self.assertFalse(ELIGIBLE(block(humidity=70, wind=9.9)))
        self.assertTrue(ELIGIBLE(block(humidity=79, wind=10)))
        self.assertFalse(ELIGIBLE(block(humidity=80, wind=10)))

    def test_driest_differs_from_earliest(self):
        hours = provider(payload()).hours("Irvine", DAY)
        self.assertEqual(select_start(hours, "earliest"), 8)
        self.assertEqual(select_start(hours, "driest"), 13)

    def test_last_start_ends_at_six(self):
        data = payload()
        data["hourly"]["precipitation_probability"][:7] = [90]*7
        self.assertEqual(select_start(provider(data).hours("Irvine", DAY), "earliest"), 15)

    def test_null_is_a_completed_result(self):
        reply = Planner(provider(payload(70))).plan(job())
        self.assertEqual((reply.status, reply.start), ("completed", None))

    def test_initial_slice_regression(self):
        data = payload()
        # Keep the first block eligible under both time conventions.
        data["hourly"]["time"].insert(0, f"{DAY}T08:00")
        for key in ("precipitation_probability", "relative_humidity_2m", "wind_speed_10m"):
            data["hourly"][key].insert(0, data["hourly"][key][0])
        def fake(url, timeout):
            return io.BytesIO(json.dumps(data).encode())
        old = prototype.earliest(fetch=fake, today=DAY-timedelta(days=1))
        self.assertEqual(old, 8)
        self.assertEqual(old, select_start(provider(data).hours("Irvine", DAY), "earliest"))


class WeatherTests(unittest.TestCase):
    def test_rain_ending_at_nine_maps_to_the_eight_oclock_slot(self):
        data = payload()
        self.assertTrue(data["hourly"]["time"][0].endswith("T09:00"))
        data["hourly"]["precipitation_probability"][0] = 80
        hours = provider(data).hours("Irvine", DAY)
        self.assertEqual((hours[0].hour, hours[0].rain), (8, 80))
        self.assertEqual(select_start(hours, "earliest"), 9)

    def test_missing_hour_fails_instead_of_splicing(self):
        data = payload()
        data["hourly"]["time"].pop(3)
        with self.assertRaises(ForecastError):
            provider(data).hours("Irvine", DAY)

    def test_bad_schema_causes_failure(self):
        data = payload()
        data["hourly"]["wind_speed_10m"][5] = None
        self.assertEqual(Planner(provider(data)).plan(job()).status, "failed")

    def test_retry_once(self):
        source = Mock()
        source.hours.side_effect = [TemporaryFailure(), "ok"]
        delay = Mock()
        self.assertEqual(RetryingForecast(source, delay).hours("Irvine", DAY), "ok")
        delay.assert_called_once_with(0.5)
        self.assertEqual(source.hours.call_count, 2)

    def test_permanent_failure_is_not_retried_or_cached(self):
        source = Mock()
        source.hours.side_effect = [ForecastError("missing data"), "ok"]
        cache = CachedForecast(RetryingForecast(source))
        with self.assertRaises(ForecastError):
            cache.hours("Irvine", DAY)
        self.assertEqual(cache.hours("Irvine", DAY), "ok")

    def test_cache_is_scoped_and_expires(self):
        source = Mock()
        clock = Mock(return_value=0)
        cache = CachedForecast(source, clock=clock)
        cache.hours("Irvine", DAY)
        cache.hours("Irvine", DAY)
        cache.hours("Seattle", DAY)
        cache.hours("Irvine", DAY+timedelta(days=1))
        self.assertEqual(source.hours.call_count, 3)
        clock.return_value = 600
        cache.hours("Irvine", DAY)
        self.assertEqual(source.hours.call_count, 4)


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.ch = Channel()
        self.consumer = ForecastConsumer(Planner(provider(payload())))
        publish(self.ch, REQUESTS, job())

    def test_publish_before_ack(self):
        self.consumer.take(self.ch)
        self.assertEqual(self.ch.events[-2:], [("publish", RESULTS), ("ack", 1)])
        props, body = self.ch.queues[RESULTS][0]
        self.assertEqual(props.delivery_mode, 2)
        self.assertEqual(props.correlation_id, str(Reply.model_validate_json(body).id))

    def test_no_ack_on_publish_failure(self):
        self.ch.fail = True
        with self.assertRaises(ConnectionError):
            self.consumer.take(self.ch)
        self.assertEqual(self.ch.events, [("publish", REQUESTS)])

    def test_bad_json_rejected_without_requeue(self):
        self.ch.queues[REQUESTS][0] = (None, b"broken")
        self.consumer.take(self.ch)
        self.assertEqual(self.ch.events[-1], ("reject", False))

    def test_mismatched_id_is_rejected(self):
        self.ch.queues[REQUESTS][0][0].correlation_id = "different"
        self.consumer.take(self.ch)
        self.assertEqual(self.ch.events[-1], ("reject", False))

    def test_partial_reply_does_not_validate(self):
        with self.assertRaises(ValidationError):
            Reply(id=job().id, status="completed", hours=block())
