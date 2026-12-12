# Live acceptance record

**Breezy, December 11, 2026, Pacific time**

The API and worker ran as separate Python 3.12 processes with RabbitMQ 4.0.5 and live [Open-Meteo](https://open-meteo.com/) data. No weather fixture or channel test double was used for this run. These are selected observations from the run. The next forecast can produce a different window.

| Step | Observation |
|---|---|
| Leave worker stopped | Submitted Irvine with the driest preference. |
| Receive the HTTP response | 202 Accepted and `/api/plans/6cf62d8b-a7b9-449a-b24e-71d372ec8f6f` |
| Inspect RabbitMQ before starting the worker | `breezy.v1.requests` reported one ready message. The status endpoint still returned `queued`. |
| Start the worker | Its log recorded `GET https://api.open-meteo.com/v1/forecast for Irvine on 2026-12-12`. |
| Verify return path | The worker published that ID to `breezy.v1.results`. The API logged the same ID as stored. |
| Read the first result | HTTP 200 and `completed` with 10 hourly samples, starting the recommended block at 10 AM and ending at 1 PM local time. |
| Check the browser | The driest block showed 1% peak precipitation probability, 50.7% mean humidity and 3.3 km/h mean wind. Selecting earliest returned 8 AM to 11 AM. Both desktop and narrow browser layouts displayed ten hours. |
| Repeat with live_check.py | The independent job below passed, including matching ID, date, status and all ten hourly slots. |

```text
202 queued /api/plans/2984f95a-0091-4347-99d4-0a35a11f7244
PASS completed Irvine 2026-12-12 local start 10 forecast hours 10
```

The worker may serve a later request from its ten-minute cache. Restarting the worker clears the cache. To reproduce the queue demonstration, use the stop and start commands in the [README](../README.md).

Hourly values from [Open-Meteo](https://open-meteo.com/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Time slots, summaries and ranking are derived by Breezy.
