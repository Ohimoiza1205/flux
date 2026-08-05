# Flux

[![CI](https://github.com/Ohimoiza1205/flux/actions/workflows/ci.yml/badge.svg)](https://github.com/Ohimoiza1205/flux/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

A real-time image generation gateway. A client opens a WebSocket, sends a
prompt, and gets streamed status updates back as the request moves through
a bounded queue and out to a generation backend, with latency broken into
named phases instead of reported as one number.

The point of this project is the queueing and observability layer, not the
model. It's the same architecture pattern I used in [Pulse](https://github.com/Ohimoiza1205/pulse)
(a telemetry ingest service sustaining ~180k concurrent readings on a
single vCPU) applied to a different kind of workload: bursty, latency
sensitive, user-facing generation requests instead of steady-state device
telemetry.

## Why this design

A generation request is expensive and slow compared to a normal API call.
If you let every incoming request fire off immediately, a burst of
traffic either exhausts your API quota, spikes your cost, or just makes
every request slow because they're all competing for the same rate limit.

The fix is a bounded queue: cap how many generations run at once
(`MAX_CONCURRENT`), cap how many more can wait behind that
(`MAX_QUEUE_DEPTH`), and reject cleanly past both instead of piling up
requests until the process runs out of memory. The client finds out
immediately if it's queued, generating, done, or rejected, and gets timing
broken into three pieces:

- `queue_wait_ms` — how long the request sat waiting for a free slot
- `generation_ms` — how long the actual model call took
- `total_ms` — end to end

Splitting those out matters because "it's slow" is meaningless until you
know whether you're slow because of your own scheduling or because of the
model call itself. Those two problems have completely different fixes.

## Architecture

```mermaid
sequenceDiagram
    participant C as Client
    participant WS as WebSocket /ws/generate
    participant Q as BoundedGenerationQueue
    participant G as Generation backend (Gemini / OpenAI)

    C->>WS: {"prompt": "..."}
    WS->>Q: submit(prompt)
    Q-->>WS: status: queued
    WS-->>C: {status: queued, queue_wait_ms: null}

    Note over Q: waits for a free concurrency slot
    Q-->>WS: status: generating
    WS-->>C: {status: generating, queue_wait_ms: 42}

    Q->>G: generate(prompt)
    G-->>Q: image bytes
    Q-->>WS: status: done
    WS-->>C: {status: done, result_url, generation_ms, total_ms}
```

## Setup

```bash
python -m venv venv
source venv/bin/activate        # venv\Scripts\activate on Windows
pip install -r requirements.txt
cp .env.example .env            # then fill in your API key, see below
uvicorn app.main:app --reload
```

Open `http://localhost:8000` for a minimal demo page, or connect directly
to `ws://localhost:8000/ws/generate`.

### Choosing a backend

Set `GENERATION_BACKEND` in `.env` to either `gemini` or `openai`, and set
the matching key:

```
GENERATION_BACKEND=gemini
GEMINI_API_KEY=your-key-here
```

Get a free Gemini key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey).

## WebSocket protocol

**Client → server**

```json
{ "prompt": "a lighthouse at sunset" }
```

**Server → client** (one or more messages per request)

```json
{
  "id": "d51db15e-6afa-45ae-9cd1-08d298c73a72",
  "status": "queued | generating | done | failed | rejected",
  "queue_wait_ms": 42.1,
  "generation_ms": 2380.4,
  "total_ms": 2422.5,
  "result_url": "/generated/1735689600000.png",
  "error": null
}
```

## Benchmarking

```bash
python load_test.py --n 20
```

Fires 20 concurrent requests against your own running server and prints
p50 / p95 / max for total time, queue wait, and generation time. Use this
to get real numbers, not guessed ones, and to see where `MAX_CONCURRENT`
and `MAX_QUEUE_DEPTH` actually start to matter as load increases.

## What this demonstrates

- Bounded concurrency and graceful degradation under load
- Latency broken into phases instead of a single aggregate number
- Applying a queueing pattern from one domain (device telemetry, in Pulse)
  to a different one (media generation) without rewriting the core idea

## Honest limitations

- This is a personal project tested under simulated load, not real
  production traffic.
- It generates images only. It doesn't touch video or audio.
- It calls a hosted generation API. It doesn't host or serve a model
  itself, so it isn't inference serving infrastructure.

## License

MIT, see [LICENSE](LICENSE).
