"""The two services share wire formats and a city catalog, never a database."""
from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

CITIES = {
    "Irvine": (33.68, -117.83, "America/Los_Angeles"),
    "Seattle": (47.61, -122.33, "America/Los_Angeles"),
    "Phoenix": (33.45, -112.07, "America/Phoenix"),
    "Chicago": (41.88, -87.63, "America/Chicago"),
    "Boston": (42.36, -71.06, "America/New_York"),
}


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    city: Literal["Irvine", "Seattle", "Phoenix", "Chicago", "Boston"]
    preference: Literal["driest", "earliest"] = "driest"


class Job(Request):
    id: UUID
    day: date


class Hour(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")
    hour: int = Field(ge=8, le=17)
    rain: int = Field(ge=0, le=100)
    humidity: int = Field(ge=0, le=100)
    wind: float = Field(ge=0)


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID
    status: Literal["completed", "failed"]
    start: int | None = Field(default=None, ge=8, le=15)
    hours: list[Hour] = Field(default_factory=list)
    error: str | None = None

    @model_validator(mode="after")
    def check_record(self):
        if self.status == "completed":
            if self.error or [h.hour for h in self.hours] != list(range(8, 18)):
                raise ValueError("A completed plan requires ten consecutive forecast hours.")
        elif not self.error or self.hours or self.start is not None:
            raise ValueError("Failed results require an error and no forecast.")
        return self
