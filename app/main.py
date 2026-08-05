"""
Flux: a real-time image generation gateway.

Client connects over WebSocket, sends a prompt, and receives streaming
status updates (queued -> generating -> done/failed) with timing broken
out into queue_wait_ms, generation_ms, and total_ms. Concurrency is capped
by BoundedGenerationQueue so a burst of requests degrades gracefully
(clients wait, or get a clean rejection) instead of taking the server down.
"""

import asyncio
import json
import os
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from dotenv import load_dotenv

from .queue_manager import BoundedGenerationQueue, Job
from .generation_client import generate

load_dotenv()

app = FastAPI(title="Flux")

GENERATED_DIR = Path(__file__).parent.parent / "generated"
GENERATED_DIR.mkdir(exist_ok=True)
app.mount("/generated", StaticFiles(directory=str(GENERATED_DIR)), name="generated")

queue = BoundedGenerationQueue(
    max_concurrent=int(os.environ.get("MAX_CONCURRENT", 4)),
    max_queue_depth=int(os.environ.get("MAX_QUEUE_DEPTH", 50)),
)


async def worker(job: Job) -> None:
    job.result_url = await generate(job.prompt)


@app.websocket("/ws/generate")
async def ws_generate(websocket: WebSocket):
    await websocket.accept()

    async def on_update(job: Job):
        await websocket.send_json(
            {
                "id": job.id,
                "status": job.status,
                "queue_wait_ms": job.queue_wait_ms,
                "generation_ms": job.generation_ms,
                "total_ms": job.total_ms,
                "result_url": job.result_url,
                "error": job.error,
            }
        )

    try:
        while True:
            raw = await websocket.receive_text()
            payload = json.loads(raw)
            prompt = payload.get("prompt", "").strip()
            if not prompt:
                await websocket.send_json({"error": "empty prompt"})
                continue
            await queue.submit(prompt, worker, on_update)
    except WebSocketDisconnect:
        pass


@app.get("/stats")
async def stats():
    return queue.stats()


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/")
async def demo():
    return FileResponse(str(Path(__file__).parent / "static_demo.html"))
