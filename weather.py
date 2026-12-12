"""Forecast port, provider adapter, bounded retry and short-lived cache."""
import json
import logging
import time
from datetime import date
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from contracts import CITIES, Hour

LOG = logging.getLogger("breezy.weather")
FORECAST = "https://api.open-meteo.com/v1/forecast"


class ForecastError(Exception):
    pass


class TemporaryFailure(ForecastError):
    pass


class Forecast(Protocol):
    def hours(self, city: str, day: date) -> list[Hour]: ...


class OpenMeteo:
    """Adapter. Convert column arrays into one local Hour object per slot."""
    def __init__(self, fetch=urlopen):
        self.fetch = fetch

    def hours(self, city, day):
        lat, lon, zone = CITIES[city]
        query = urlencode(dict(latitude=lat, longitude=lon, timezone=zone,
                               start_date=day.isoformat(), end_date=day.isoformat(),
                               hourly="precipitation_probability,relative_humidity_2m,wind_speed_10m"))
        LOG.info("GET %s for %s on %s", FORECAST, city, day)
        try:
            with self.fetch(FORECAST + "?" + query, timeout=6) as response:
                data = json.load(response)["hourly"]
            hours = []
            for hour in range(8, 18):
                # Rain probability at 09:00 describes 08:00–09:00.
                # Use the end-of-hour sample for humidity and wind as well.
                i = data["time"].index(f"{day}T{hour+1:02d}:00")
                hours.append(Hour(hour=hour, rain=data["precipitation_probability"][i],
                                  humidity=data["relative_humidity_2m"][i],
                                  wind=data["wind_speed_10m"][i]))
            return hours
        except HTTPError as exc:
            if exc.code >= 500 or exc.code == 429:
                raise TemporaryFailure("Weather service is busy. Try again shortly.") from exc
            raise ForecastError("The provider declined the forecast request.") from exc
        except (URLError, OSError) as exc:
            raise TemporaryFailure("Could not reach Open-Meteo. Check the connection and retry.") from exc
        except (KeyError, ValueError, TypeError, AttributeError, IndexError) as exc:
            raise ForecastError("The hourly forecast is incomplete. Try again later.") from exc


class RetryingForecast:
    """Decorator. Retry just one transient failure before surfacing it."""
    def __init__(self, source: Forecast, sleep=time.sleep):
        self.source, self.sleep = source, sleep

    def hours(self, city, day):
        try:
            return self.source.hours(city, day)
        except TemporaryFailure:
            self.sleep(0.5)
            return self.source.hours(city, day)


class CachedForecast:
    """Proxy. One worker owns this in-memory cache. Never cache errors."""
    def __init__(self, source: Forecast, clock=time.monotonic, ttl=600):
        self.source, self.clock, self.ttl = source, clock, ttl
        self.cache = {}

    def hours(self, city, day):
        now = self.clock()
        self.cache = {k: v for k, v in self.cache.items() if v[0] > now}
        key = (city, day)
        if key not in self.cache:
            self.cache[key] = (now + self.ttl, self.source.hours(city, day))
        else:
            LOG.info("Forecast cache hit for %s on %s", city, day)
        return self.cache[key][1]
