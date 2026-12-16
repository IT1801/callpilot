import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketException, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from loguru import logger
from pipecat.workers.runner import WorkerRunner

from bot import build_worker, jsonl_appender, load_configs, results_file_for, run_header_record

STATIC_DIR = Path(__file__).parent / "static"

load_dotenv()
logger.remove()
logger.add(sys.stderr, level="INFO")

configs = load_configs()
app = FastAPI()


@app.get("/")
async def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/configs")
async def list_configs() -> list[dict]:
    return [{"name": c.name, "description": c.description} for c in configs.values()]


@app.websocket("/ws")
async def voice_loop(websocket: WebSocket, config: str = "baseline") -> None:
    if config not in configs:
        raise WebSocketException(code=status.WS_1008_POLICY_VIOLATION, reason=f"Unknown config '{config}'")
    await websocket.accept()
    await run_session(websocket, configs[config])


async def run_session(websocket: WebSocket, config) -> None:
    started_at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    append_record = jsonl_appender(results_file_for(config, started_at))
    await append_record(run_header_record(config, started_at))
    worker = build_worker(config, websocket, append_record)
    runner = WorkerRunner(handle_sigint=False)
    await runner.add_workers(worker)
    await runner.run()


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("SPIKE_HOST", "127.0.0.1"), port=8000)
