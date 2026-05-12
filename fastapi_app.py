"""FastAPI REST API — mirrors the Flask web UI as a JSON interface."""

from __future__ import annotations

import os
import sys
import signal
import subprocess
from typing import Optional

from fastapi import FastAPI, BackgroundTasks, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from utils.embeddings import load_embeddings, validate_name

app = FastAPI(title="Face Recognition API", version="1.0.0")
PID_FILE = "yolo_camera.pid"


# ── Process helpers ──────────────────────────────────────────────────────────

def _is_camera_running() -> bool:
    if not os.path.isfile(PID_FILE):
        return False
    try:
        with open(PID_FILE, "r") as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
        return True
    except (OSError, ValueError):
        return False


def _start_camera() -> bool:
    if _is_camera_running():
        return False
    p = subprocess.Popen(
        [sys.executable, "yolo_camera.py"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with open(PID_FILE, "w") as f:
        f.write(str(p.pid))
    return True


def _stop_camera() -> bool:
    if not os.path.isfile(PID_FILE):
        return False
    try:
        with open(PID_FILE, "r") as f:
            pid = int(f.read().strip())
        if pid == os.getpid():
            return False
        try:
            import psutil
            p = psutil.Process(pid)
            if "yolo_camera.py" not in " ".join(p.cmdline()).lower():
                return False
            p.terminate()
        except ImportError:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 f"(Get-CimInstance Win32_Process -Filter 'ProcessId={pid}').CommandLine"],
                capture_output=True, text=True, timeout=5,
            )
            if "yolo_camera.py" not in (result.stdout or "").lower():
                return False
            os.kill(pid, signal.SIGTERM)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return False
    finally:
        try:
            os.remove(PID_FILE)
        except OSError:
            pass
    return True


# ── Request / Response models ────────────────────────────────────────────────

class EnrollRequest(BaseModel):
    name: str
    count: int = 8
    auto: bool = False

    @field_validator("name")
    @classmethod
    def _check_name(cls, v: str) -> str:
        return validate_name(v)

    @field_validator("count")
    @classmethod
    def _check_count(cls, v: int) -> int:
        if not 1 <= v <= 100:
            raise ValueError("count must be between 1 and 100")
        return v


class AddUserRequest(BaseModel):
    name: str
    count: int = 5
    rebuild: bool = False

    @field_validator("name")
    @classmethod
    def _check_name(cls, v: str) -> str:
        return validate_name(v)

    @field_validator("count")
    @classmethod
    def _check_count(cls, v: int) -> int:
        if not 1 <= v <= 100:
            raise ValueError("count must be between 1 and 100")
        return v


# ── Routes ───────────────────────────────────────────────────────────────────

@app.get("/status")
def api_status() -> dict:
    return {"camera_running": _is_camera_running()}


@app.post("/start_camera")
def api_start_camera(background_tasks: BackgroundTasks) -> dict:
    if _is_camera_running():
        return {"started": False, "detail": "Camera already running"}
    background_tasks.add_task(_start_camera)
    return {"started": True}


@app.post("/stop_camera")
def api_stop_camera() -> dict:
    stopped = _stop_camera()
    return {"stopped": stopped}


@app.post("/enroll")
def api_enroll(item: EnrollRequest, background_tasks: BackgroundTasks) -> dict:
    cmd = [sys.executable, "enroll.py", "--name", item.name, "--count", str(item.count)]
    if item.auto:
        cmd.append("--auto")
    background_tasks.add_task(subprocess.Popen, cmd)
    return {"enroll_started": True, "name": item.name}


@app.post("/add_user")
def api_add_user(item: AddUserRequest, background_tasks: BackgroundTasks) -> dict:
    cmd = [sys.executable, "add_user.py", "--name", item.name, "--count", str(item.count)]
    if item.rebuild:
        cmd.append("--rebuild")
    background_tasks.add_task(subprocess.Popen, cmd)
    return {"capture_started": True, "name": item.name}


@app.post("/rebuild_embeddings")
def api_rebuild(background_tasks: BackgroundTasks) -> dict:
    background_tasks.add_task(
        subprocess.Popen,
        [sys.executable, "build_embeddings.py", "--sources", "faces", "--out", "embeddings.npz"],
    )
    return {"rebuild_started": True}


@app.get("/embeddings")
def api_embeddings() -> dict:
    embs, names_arr = load_embeddings("embeddings.npz")
    if names_arr is None:
        return {"exists": False, "count": 0, "names": []}
    return {
        "exists": True,
        "count": int(embs.shape[0]) if embs is not None else 0,
        "names": list(names_arr),
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
