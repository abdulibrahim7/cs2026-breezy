"""REST, static browser client and a background relay in one API process."""
import logging
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event, Thread
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from broker import Relay, serve
from contracts import CITIES, Job, Request
from store import JobStore

WEB = Path(__file__).parent / "web"


def create_app(path, online=True):
    store = JobStore(path)

    @asynccontextmanager
    async def lifespan(api):
        stop = Event()
        if online:
            logging.basicConfig(level=logging.INFO)
            thread = Thread(target=serve, args=(Relay(store).step, stop), daemon=True)
            thread.start()
        try:
            yield
        finally:
            if online:
                stop.set()
                thread.join(timeout=5)

    api = FastAPI(title="Breezy", version="1.0", lifespan=lifespan)
    api.mount("/static", StaticFiles(directory=WEB), name="assets")

    @api.get("/", include_in_schema=False)
    def index():
        return FileResponse(WEB / "index.html")

    @api.get("/api/cities")
    def cities():
        return {name: data[2] for name, data in CITIES.items()}

    @api.post("/api/plans", status_code=202)
    def submit(form: Request, response: Response):
        """Persist tomorrow in the city's time zone, even if delivery is delayed."""
        zone = ZoneInfo(CITIES[form.city][2])
        tomorrow = datetime.now(zone).date() + timedelta(days=1)
        job = Job(id=uuid4(), day=tomorrow, **form.model_dump())
        store.add(job)
        location = f"/api/plans/{job.id}"
        response.headers["Location"] = location
        return {**job.model_dump(), "status": "queued", "url": location}

    @api.get("/api/plans/{key}")
    def result(key: UUID):
        record = store.get(key)
        if record is None:
            raise HTTPException(404, "Plan not found.")
        return record

    return api


app = create_app(os.getenv("BREEZY_DB", "breezy.sqlite"))
