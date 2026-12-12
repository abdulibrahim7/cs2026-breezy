"""Laundry policy. Hours are city-local and each block lasts three hours."""
from statistics import mean

from contracts import Hour, Job, Reply
from weather import Forecast, ForecastError


# Composite. A group can contain a simple test or other groups.
class AllOf:
    def __init__(self, *rules):
        self.rules = rules

    def __call__(self, block):
        return all(rule(block) for rule in self.rules)


class AnyOf:
    def __init__(self, *rules):
        self.rules = rules

    def __call__(self, block):
        return any(rule(block) for rule in self.rules)


def low_rain(block):
    return max(h.rain for h in block) < 30


def humidity_below(limit):
    return lambda block: mean(h.humidity for h in block) < limit


def breezy(block):
    return mean(h.wind for h in block) >= 10


ELIGIBLE = AllOf(low_rain, AnyOf(humidity_below(70), AllOf(humidity_below(80), breezy)))


# Strategy. Rank only blocks that already met the eligibility policy.
def earliest(block):
    return block[0].hour


def driest(block):
    return max(h.rain for h in block), mean(h.humidity for h in block), earliest(block)


RANKINGS = {"earliest": earliest, "driest": driest}


def select_start(hours: list[Hour], preference: str):
    candidates = (hours[i:i+3] for i in range(len(hours)-2))
    winner = min(filter(ELIGIBLE, candidates), key=RANKINGS[preference], default=None)
    return winner[0].hour if winner else None


class Planner:
    """Facade. A request consumer needs only the single Job -> Reply operation."""
    def __init__(self, forecast: Forecast):
        self.forecast = forecast

    def plan(self, job: Job) -> Reply:
        try:
            hours = self.forecast.hours(job.city, job.day)
        except ForecastError as exc:
            return Reply(id=job.id, status="failed", error=str(exc))
        start = select_start(hours, job.preference)
        return Reply(id=job.id, status="completed", start=start, hours=hours)
