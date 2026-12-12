# AI-assisted development instructions

Abdullah Ibrahim • Breezy • Part 2

The assignment asks an LLM to implement the design. These are the working instructions used with ChatGPT (Codex), organized by development pass.

## 1. Baseline

Create a small runnable Python prototype for finding a three-hour outdoor laundry window tomorrow. Have one function call Open-Meteo with city coordinates and a local timezone, index its parallel hourly arrays and pick the earliest qualifying block. Preserve it in docs/before. Keep this application independent of the motorsports project.

## 2. Boundaries and refactor

Move weather processing into a standalone worker. The REST service owns SQLite and an outbox. Return HTTP 202 with a status URL after the local transaction. Use durable RabbitMQ request and reply queues, persistent publications, publisher confirms, and manual acknowledgments. Handle a repeated result without overwriting the first one. Use an Adapter for forecast arrays, a retry Decorator for transient errors, and a caching Proxy keyed by city and date. Compose the eligibility rules, offer earliest and driest Strategies, hide the workflow behind a Facade, and share a consumer Template Method.

## 3. Interface and checks

Create a browser planner with named cities, a visible pending state, a local-time forecast, and clear alternatives when no window qualifies or the provider fails. Attribute Open-Meteo. Supply a Docker Compose launch and an independent test path. Test rules, decoding, storage, retries, duplicates, invalid input and outages. Exercise a real queue with a stopped worker, then resume and verify a live result. Provide use cases, diagrams, trade-offs and a step-by-step code walkthrough.
