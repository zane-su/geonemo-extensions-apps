"""Run CPU inference outside the API process. Task snapshots are immutable after completion."""

import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from threading import Lock
from time import monotonic
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse

from geoext.lab import CPU, ROOT, read, save
from geoext.samples import OPS, asset, dataset, index, query, summary
from geoext.samples import contracts as samples
from geoext.samples.profile import profile
from geoext.settings import basic

from . import DAYS, MODELS, PREFIX, RUN, RUNS, artifact, run_dir, sites, task
from .contracts import SCHEMAS, resolve

pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="earth")
lock = Lock()
active = set()
terminal = {"succeeded", "failed"}


def now():
    return datetime.now(timezone.utc).isoformat()


def run(row):
    uid = row["id"]
    start = monotonic()
    folder = run_dir(uid)
    try:
        row.update(status="running", phase="inference", started=now())
        save(folder / "task.json", row)
        with (folder / "worker.log").open("wb") as log:
            proc = subprocess.run(
                [CPU, "-B", "-m", "geoext.earth.infer", uid],
                stdout=log,
                stderr=subprocess.STDOUT,
                check=False,
                timeout=1200,
                cwd=ROOT,
                env=dict(
                    basic(),
                    HF_HUB_OFFLINE="1",
                    HF_HUB_DISABLE_TELEMETRY="1",
                    GDAL_NUM_THREADS="2",
                    OPJ_NUM_THREADS="2",
                ),
            )
        if proc.returncode:
            raise RuntimeError("Worker failed")
        result = read(folder / "result.json")
        row["earth"].update(result)
        row.update(status="succeeded", phase="complete", revision=result["revision"])
    except Exception as exc:  # noqa: BLE001 - preserve a terminal state for every background worker
        row.update(
            status="failed",
            phase="failed",
            error="timeout" if isinstance(exc, subprocess.TimeoutExpired) else "inference_failed",
        )
    finally:
        row.update(completed=now(), elapsed=round(monotonic() - start, 3))
        with lock:
            save(folder / "task.json", row)
            active.discard(uid)


def current(uid):
    with lock:
        row = task(uid)
        if row["status"] not in terminal and uid not in active:
            row.update(status="failed", phase="failed", error="interrupted", completed=now())
            save(run_dir(uid) / "task.json", row)
        return row


def submit(name, args, source, batch):
    if name in OPS:
        spec = samples.resolve(name, args)
        model = samples.description(name, args)
        inputs = spec["samples"]
    else:
        spec = resolve(name, args)
        model = "OlmoEarth v1.2 Nano" if args.get("mode") == "nano" else MODELS[name]
        inputs = [r["product_uri"] for d, r in sites()[spec["site"]].items() if d in spec["days"]]
    uid = "ep_" + uuid4().hex
    folder = run_dir(uid)
    row = {
        "id": uid,
        "kind": "benchmark" if name in OPS else name,
        "source": source,
        "batch": batch,
        "model": model,
        "created": now(),
        "status": "queued",
        "phase": "queued",
        "observation": spec["site"],
        "inputs": inputs,
        "earth": dict(**spec, args=args, frames=[]),
    }
    with lock:
        if len(active) >= 10:
            raise HTTPException(429, "CPU 队列已满")
        folder.mkdir(mode=0o700)
        save(folder / "task.json", row)
        active.add(uid)
        pool.submit(run, row.copy())
    return row


def guard(request: Request):
    h = request.headers
    if h.get("x-geonemo-project-id", "default") != "default" or h.get("host") not in {
        "127.0.0.1:18103",
        "localhost:18103",
    }:
        raise HTTPException(403, "Local project only")
    if request.method == "POST" and (
        h.get("x-earth-client") not in {"pi", "qwen", "api", "pack"}
        or "origin" in h
        or "sec-fetch-site" in h
    ):
        raise HTTPException(403, "Use the local client")


def pack_router(name):
    api = APIRouter(
        prefix="" if name in OPS else PREFIX, tags=["Earth packs"], dependencies=[Depends(guard)]
    )
    schema = samples.SCHEMAS[name] if name in OPS else SCHEMAS[name]

    @api.post("/" + name + "/runs", operation_id="earth_" + name + "_submit", status_code=202)
    def launch(body: schema, request: Request):
        batch = request.headers.get("x-earth-batch")
        if batch and not re.fullmatch("eg_[a-f0-9]{32}", batch):
            raise HTTPException(422, "Invalid batch")
        try:
            return submit(
                name,
                body.model_dump(exclude_none=name in OPS),
                request.headers["x-earth-client"],
                batch,
            )
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    return api


def shared_router():
    api = APIRouter(prefix=PREFIX, tags=["Earth packs"], dependencies=[Depends(guard)])
    for op in OPS:
        api.include_router(pack_router(op), prefix="")

    @api.get("/datasets")
    def datasets():
        return {"datasets": index()}

    @api.get("/datasets/{key}")
    def detail(key: str):
        try:
            data = dataset(key)
            return {**summary(data), "items": data["rows"]}
        except (OSError, ValueError):
            raise HTTPException(404, "Unknown collection")

    @api.get("/previews/{version}/{sample_id}")
    def preview(version: str, sample_id: str):
        try:
            doc = dataset(sample_id.split("_")[0], version)
            return FileResponse(
                asset(doc, sample_id + ".png"),
                media_type="image/png",
                headers={"X-Content-Type-Options": "nosniff"},
            )
        except (OSError, ValueError):
            raise HTTPException(404, "Unknown sample")

    @api.post("/samples/profile")
    def get_profile(body: samples.Profile):
        try:
            return profile(**body.model_dump(exclude_none=True))
        except (OSError, ValueError, KeyError) as exc:
            raise HTTPException(422, str(exc) if isinstance(exc, ValueError) else "时序校验失败")

    @api.get("/datasets/{key}/{version}/{sample_id}/series")
    def view_profile(key: str, version: str, sample_id: str):
        try:
            args = samples.Profile(dataset=key, version=version, target=sample_id, limit=96)
            return profile(**args.model_dump())
        except (OSError, ValueError, KeyError):
            raise HTTPException(404, "未找到时序")

    @api.post("/samples/search")
    def search(body: samples.Search):
        try:
            return query(dataset(body.dataset, body.version), body.model_dump())
        except (OSError, ValueError):
            raise HTTPException(422, "数据集或版本不可用")

    @api.get("/catalog")
    def catalog():
        from .catalog import metadata

        return {"scope": "geonemo-earth", "transport": "stdio", "tools": metadata()}

    @api.get("/sites")
    def inventory():
        return {"dates": DAYS, "sites": list(sites()), "size": 128, "gsd": 10, "models": MODELS}

    @api.get("/runs")
    def history():
        rows = []
        skipped = 0
        for f in RUNS.iterdir():
            if re.fullmatch(RUN, f.name):
                try:
                    rows.append(current(f.name))
                except (OSError, ValueError, KeyError):
                    skipped += 1
        return {"tasks": sorted(rows, key=lambda r: r["created"], reverse=True), "skipped": skipped}

    @api.get("/runs/{run_id}")
    def state(run_id: str):
        try:
            return current(run_id)
        except (ValueError, OSError):
            raise HTTPException(404, "Unknown run")

    @api.get("/runs/{run_id}/files/{name}")
    def download(run_id: str, name: str):
        try:
            path = artifact(state(run_id), name)
        except (ValueError, OSError):
            raise HTTPException(404, "Missing or invalid artifact")
        return FileResponse(path, headers={"X-Content-Type-Options": "nosniff"})

    return api
