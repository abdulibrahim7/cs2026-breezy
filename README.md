# Breezy — Part 2, distributed application

**Abdullah Ibrahim**  
CS 2026 final project

A resident wants to line-dry laundry tomorrow. Breezy compares three-hour windows from 8 AM to 6 PM in the chosen city's local time. A REST service saves the request, RabbitMQ carries the work, and a separate Python worker uses a public forecast. The user can ask for an early start or prioritize dry conditions. The rules are a planning heuristic. They cannot guarantee that a load will dry.

## Run with Docker Desktop and Compose v2

Run these commands at the root of this repository. The first build needs internet access for images and packages. The worker needs internet access for live forecasts.

```sh
docker compose up -d --build
docker compose ps
docker compose exec -T api python -m unittest discover -v
docker compose exec -T api python live_check.py
```

Open [Breezy](http://127.0.0.1:8002/), the [REST explorer](http://127.0.0.1:8002/docs) or the [local RabbitMQ console](http://127.0.0.1:15672/). The console uses `breezy` and `localdemo` for local development only. The broker's AMQP port stays on the internal Compose network. Stop with `docker compose down`. Named volumes keep the broker and job database.

### Native alternative

Use Python 3.12 and a running local RabbitMQ 4 broker on port 5672 with the standard local guest account. Use the same folder and environment in all terminals. This method does not need Docker. Do not run both deployments on the same application port.

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest discover -v
python -m uvicorn api:app --host 127.0.0.1 --port 8002
```

In a second terminal in the same directory, run `.venv/bin/python worker.py`. In a third, run `.venv/bin/python live_check.py`. Control-C stops each Python process. If using another broker, set `AMQP_URL` in both processes. Set a common `QUEUE_PREFIX` for isolation if needed. `BREEZY_DB` changes the API's database path only. Default values are in [broker.py](broker.py) and [api.py](api.py).

## Requirements and use cases

| Requirement | Actor and action | Observable result |
|---|---|---|
| B1. Accept a valid plan | A resident selects Irvine, Seattle, Phoenix, Chicago or Boston and a preference. | HTTP 202 returns a unique ID, tomorrow's date in the selected city and a status URL. Invalid inputs return 422. |
| B2. Save before dispatch | The API accepts a job while the worker or broker is down. | The API retains a queued request. The outbox survives broker downtime. A confirmed request waits on RabbitMQ for the worker. |
| B3. Obtain a real forecast | The worker calls Open-Meteo for the requested local date, or reuses a successful forecast less than ten minutes old. | Ten hourly samples cover the entire search period. Missing or invalid fields produce a visible failure. |
| B4. Select a window | The resident asks for the earliest or driest qualifying block. | The interface highlights the three hours and explains the result. No suitable block is a completed response with a null start. |
| B5. Retrieve the result | The browser polls the returned status URL. | The original ID resolves to queued, completed or failed. An unknown UUID returns 404. A repeated result cannot overwrite a terminal result. |

## Architecture and UML

![REST service, broker and worker](docs/uml/architecture.svg)

| Boundary | Owns | How it communicates |
|---|---|---|
| Browser | Current form, selected job URL and rendered hours | Sends HTTP JSON to the API. Polls once per second for up to two minutes, then offers **Check again**. |
| [REST service](api.py) and [store](store.py) | City-local target date, jobs, results and pending publications in SQLite | The API's background relay publishes to `breezy.v1.requests` and reads `breezy.v1.results`. |
| [RabbitMQ transport](broker.py) | Two durable queues with persistent JSON deliveries | AMQP with mandatory routing, publisher confirms and manual acknowledgments. |
| [Worker](worker.py) | Weather access, a per-process cache and [selection rules](planner.py) | Consumes requests and publishes replies. It has no SQLite volume and never writes the API's database. |
| [Open-Meteo](https://open-meteo.com/en/docs) | Public weather forecast | The worker makes an HTTPS GET to `https://api.open-meteo.com/v1/forecast`. No API key is needed for this educational demo. |

The service boundaries isolate network latency from the incoming HTTP request. A resident can check a job while the worker is stopped. Workers can run separately or on another host with a common broker. One API process owns the database and relay. That decision keeps the project small and limits horizontal scaling of the API. The costs include eventual consistency, extra processes and duplicate delivery handling.

[Use cases](docs/uml/use-cases.svg), [class diagram](docs/uml/classes.svg), [sequence diagram](docs/uml/sequence.svg) and [editable PlantUML sources](docs/uml/) supplement the deployment view.

## REST and message flow

```sh
curl -i -X POST http://127.0.0.1:8002/api/plans \
  -H 'Content-Type: application/json' \
  -d '{"city":"Irvine","preference":"driest"}'
```

Use `GET /api/cities` to list city names and time zones. The POST returns a `Location` header and a matching `url` in JSON. Append that path to `http://127.0.0.1:8002` for a GET, or use **Open result JSON**. Server-side validation is defined in [contracts.py](contracts.py).

1. `submit` fixes the target date at request time. `JobStore.add` inserts both the job and outbox row in one SQLite transaction before the 202 response. The response means the API has accepted the work.
2. `Relay.step` reads up to 20 pending jobs. Each Job contains `id`, `city`, `preference` and `day`. The AMQP correlation ID equals the job UUID. Only a confirmed publish permits removal of the outbox row.
3. `ForecastConsumer.take` reads one request. It checks schema and correlation ID, then calls `Planner.plan`. Invalid messages are rejected without requeue to prevent an endless loop.
4. A cache miss calls Open-Meteo using latitude, longitude, timezone, start and end date, and three hourly fields. The [provider's variable definition](https://open-meteo.com/en/docs#hourly_parameter_definition) assigns precipitation probability to the preceding hour. A sample at 09:00 represents rain for 08:00–09:00. The adapter samples humidity and wind at that same end time. It looks up each local timestamp separately.
5. The worker publishes a Reply containing the same ID, status, start hour, hours and error. It acknowledges the request after the broker confirms the reply. A handled provider failure becomes a failed reply. An unhandled disconnection leaves unacknowledged work available for redelivery.
6. `ResultConsumer` commits the first valid result with `WHERE id=? AND result IS NULL`, then acknowledges the reply. The browser's next GET shows the saved terminal result. A crash after sending but before cleanup may repeat work. The write guard protects the first result. Delivery is at least once under normal recovery conditions.

See RabbitMQ's [publisher confirms and consumer acknowledgments](https://www.rabbitmq.com/docs/confirms) for the two independent handoffs. The relay and worker use short polling for clarity at classroom scale. Production work would need access control, dead-letter handling, monitoring and a retention policy. Keep the demo local.

## How the worker chooses

Eight candidate blocks start on the hour from 8 AM through 3 PM. Each covers three consecutive hours. Every hourly probability of precipitation must be below 30%. Mean relative humidity must be below 70%, or below 80% with mean wind at least 10 km/h. These thresholds are application choices.

**Earliest** minimizes start time. **Driest** minimizes the highest hourly rain probability, then mean humidity, then the start hour. A forecast with no eligible block returns `completed` with `start: null` and all ten hours. If the provider fails, the response is `failed` with a message and no hours.

## Seven design patterns

| Pattern | Implementation | Why it fits |
|---|---|---|
| Adapter | [weather.py](weather.py), `OpenMeteo.hours` | Convert provider arrays and end timestamps into validated Hour objects. A different provider can implement the same interface. |
| Decorator | [weather.py](weather.py), `RetryingForecast` | Wrap any forecast source with one delayed retry for transient failures. Malformed data skips retry. |
| Proxy | [weather.py](weather.py), `CachedForecast` | Control access to the network using a ten-minute cache keyed by city and day. Changing priority reuses valid data. |
| Composite | [planner.py](planner.py), `AllOf`, `AnyOf` and `ELIGIBLE` | A group and a single rule both accept a block and return a boolean. Nesting represents the alternative humidity and wind conditions. |
| Strategy | [planner.py](planner.py), `earliest` and `driest` | Interchange ranking policies while preserving eligibility rules and shared candidate generation. |
| Facade | [planner.py](planner.py), `Planner.plan` | The worker requests one reply for one job. Forecast retrieval, domain decisions and expected provider errors stay behind this method. |
| Template Method | [broker.py](broker.py), `Consumer.take`, `ForecastConsumer` and `ResultConsumer` | Keep parsing, correlation checks, rejection and acknowledgment in one order. Subclasses supply the queue, contract and handle operation. |

The transactional outbox and first-result guard address failure recovery in addition to the seven patterns above.

## Refactoring evidence

The [original synchronous slice](docs/before/prototype.py) is runnable with `python docs/before/prototype.py` and internet access. It is excluded from normal application execution.

| Before | After | Benefit |
|---|---|---|
| One function made a blocking request, indexed columns and returned the first eligible hour. | The API commits locally. A separate worker processes a typed job and returns a typed reply. | The API remains responsive while forecasts run. The demonstration can stop and resume the worker. |
| Raw provider indexes treated a timestamp as the start of a rain interval. | The adapter maps end timestamps to their preceding intervals. A regression test puts rain at 09:00 and excludes the 08:00 start. | A one-hour alignment error is fixed in one place. |
| Eligibility, choice and networking shared the same loop. | A rule tree filters blocks. Ranking callables select one. A retry wrapper and cache surround the provider. | Test boundaries without a live forecast and change preference without an extra network call. |
| A process interruption lost the in-flight operation. | Durable messaging, an outbox and a conditional write handle recovery. | Failed publication can be retried, and a duplicate result cannot replace the record. |

## Verification

[17 unit and component tests](tests/test_unit.py) cover the rules, time alignment, provider boundaries, message contracts, confirms, cache, retry and rejection paths. [Five acceptance tests](tests/test_acceptance.py) exercise actual REST routes, the SQLite store, relay and worker with deterministic weather and an in-memory channel double. [live_check.py](live_check.py) separately exercises a running deployment. See [test output](docs/test-output.txt), the [live run record](docs/live-run.md) and [AI-assisted instructions](docs/PROMPTS.md).

For the clearest demonstration, let all prior jobs finish. Run `docker compose stop worker`, submit a plan and run `docker compose exec -T rabbitmq rabbitmqctl list_queues name messages_ready messages_unacknowledged`. Look for a ready request. Run `docker compose start worker` and watch the original plan complete. Use `docker compose logs --tail 12 worker` to see the provider call. A forecast may legitimately have no qualifying window.

Forecast data by [Open-Meteo](https://open-meteo.com/) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Breezy maps hourly intervals, computes block averages and ranks the results.
