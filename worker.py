"""Run with python worker.py. This process has no database path or HTTP routes."""
import logging
from threading import Event

from broker import ForecastConsumer, serve
from planner import Planner
from weather import CachedForecast, OpenMeteo, RetryingForecast


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    source = CachedForecast(RetryingForecast(OpenMeteo()))
    consumer = ForecastConsumer(Planner(source))
    try:
        serve(consumer.take, Event())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
