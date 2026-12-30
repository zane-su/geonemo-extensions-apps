"""Loopback-only Pi Web. The existing paired-Mac gateway can relay the same UI."""

import asyncio
import hashlib
import http.client
import json
import os
import re
import shutil
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from aiohttp import web

import qwenpi as pi
from geoext import earth, samples
from geoext.pilink.permissions import explicit_read_only
from geoext.settings import save

from . import PORT, media
from .runtime import TOOLS, rpc

STATIC = Path(__file__).parent / "static"
FILES = {
    name: STATIC / name
    for name in (
        "index.html",
        "app.css",
        "app.js",
        "pi.svg",
        "maritime.css",
        "maritime.js",
        "viewer.css",
        "scenes.js",
        "scenes.css",
    )
}
FILES["marked.js"] = pi.ROOT / "node/node_modules/marked/lib/marked.esm.js"
SESSIONS = pi.ROOT / "web"
ID = r"[a-f0-9]{32}"
ROUTES = {"list", "open", "delete", "chat"}
LOCK = asyncio.Lock()


@web.middleware
async def protect(req, handler):
    hosts = req.headers.getall("Host", [])
    if (
        len(hosts) != 1
        or hosts[0] not in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
        or req.remote != "127.0.0.1"
        or "Upgrade" in req.headers
        or "Content-Encoding" in req.headers
        or not req.raw_path.startswith("/")
        or req.path.startswith("//")
        or "\\" in req.path
    ):
        raise web.HTTPForbidden()
    origin = req.headers.getall("Origin", [])
    if (origin or req.method == "POST") and origin != ["http://" + hosts[0]]:
        raise web.HTTPForbidden()
    if req.method == "POST":
        if (
            req.content_type != "application/json"
            or req.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
        ):
            raise web.HTTPForbidden()
    elif req.method not in {"GET", "HEAD"} or req.can_read_body:
        raise web.HTTPForbidden()
    return await handler(req)


async def headers(_, response):
    policy = response.headers.get("Content-Security-Policy")
    response.headers.update(
        {
            "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Cross-Origin-Resource-Policy": "same-origin",
            "Cache-Control": "private, no-store",
        }
    )

    if policy:
        response.headers["Content-Security-Policy"] = policy


def health():
    try:
        pi.check()
        ready = True
    except (OSError, RuntimeError, ValueError, KeyError, http.client.HTTPException):
        ready = False
    try:
        pi.check("fastflow")
        fastflow = True
    except (OSError, RuntimeError, ValueError, KeyError, http.client.HTTPException):
        fastflow = False
    connection = http.client.HTTPConnection("127.0.0.1", 18102, timeout=2)
    try:
        connection.request("GET", "/v1/health/ready")
        api = connection.getresponse().status == 200
    except (OSError, http.client.HTTPException):
        api = False
    finally:
        connection.close()
    return {"model": ready, "fastflow": fastflow, "geo": api, "busy": LOCK.locked()}


async def status(req):
    return web.json_response(await asyncio.to_thread(health))


async def file(req):
    name = req.match_info.get("name", "index.html")
    if name == "scenes":
        name = "index.html"
    if name == "maritime":
        raise web.HTTPFound("/maritime/")
    if name not in FILES:
        raise web.HTTPNotFound()
    return web.FileResponse(FILES[name])


def preview(kind, ref, name):
    if kind == "sample" and re.fullmatch(samples.SID, name):
        version = None if ref == "current" else ref
        doc = samples.dataset(name.split("_")[0], version)
        return samples.asset(doc, name + ".png")
    if kind == "run" and re.fullmatch(r"[0-9]{1,3}", name):
        row = earth.task(ref)
        frames = row["earth"]["frames"]
        if int(name) >= len(frames):
            raise ValueError("Missing frame")
        filename = frames[int(name)]["layer"]
        if not re.fullmatch(r"(?:layer|source)-[0-9]+\.png", filename):
            raise ValueError("Invalid image name")
        return earth.artifact(row, filename)
    raise ValueError("Unknown preview")


async def image(req):
    try:
        path = await asyncio.to_thread(preview, **dict(req.match_info))
        return web.Response(body=path.read_bytes(), content_type="image/png")
    except (OSError, ValueError, KeyError):
        raise web.HTTPNotFound()


def require(ok, message="请求格式错误"):
    if not ok:
        raise web.HTTPBadRequest(text=message)


def record(path):
    view = json.loads((path / "view.json").read_text())
    view.setdefault("backend", "lora")
    return view


def index(root):
    rows = []
    for path in root.glob("*/view.json"):
        value = record(path.parent)
        rows.append({key: value[key] for key in ("id", "title", "updated", "mode", "backend")})
    return sorted(rows, key=lambda x: x["updated"], reverse=True)


async def api(req):
    op = req.match_info["op"]
    if op not in ROUTES:
        raise web.HTTPNotFound()
    try:
        body = await req.json()
    except (ValueError, UnicodeError):
        raise web.HTTPBadRequest(text="无法解析请求")
    require(isinstance(body, dict))
    token = body.get("client")
    require(isinstance(token, str) and re.fullmatch(r"[a-f0-9]{64}", token))
    root = SESSIONS / hashlib.sha256(token.encode()).hexdigest()
    if op == "list":
        return web.json_response(index(root))
    uid = body.get("id")
    require(isinstance(uid, str) and re.fullmatch(ID, uid))
    path = root / uid
    exists = (path / "view.json").is_file()
    if op != "chat" and not exists:
        raise web.HTTPNotFound(text="此会话不存在")
    if op == "open":
        return web.json_response(record(path))
    if LOCK.locked():
        raise web.HTTPConflict(text="Pi 正在处理另一条请求，请稍后重试。")
    async with LOCK:
        if op == "delete":
            shutil.rmtree(path)
            return web.json_response({"deleted": True})
        mode, effort, question = (body.get(k) for k in ("mode", "effort", "question"))
        backend = body.get("backend", "lora")
        require(backend in ("lora", "fastflow"), "不支持此推理后端")
        require(isinstance(mode, str) and mode in TOOLS and effort in ("low", "high", "xhigh"))
        require(isinstance(question, str) and 0 < len(question.strip()) <= 12000)
        question = question.strip()
        read_only = body.get("read_only", False)
        require(isinstance(read_only, bool) and (mode == "geo" or not read_only))
        read_only = mode == "geo" and (read_only or explicit_read_only(question))
        require(not question.startswith(("/", "!")), "此处仅接受自然语言问题。")
        view = (
            record(path)
            if exists
            else {
                "mode": mode,
                "backend": backend,
                "title": question.splitlines()[0][:36],
                "id": uid,
                "turns": [],
            }
        )
        if view["backend"] != backend:
            raise web.HTTPConflict(text="这段对话已绑定原模型，请新建对话切换。")
        if view["mode"] != mode or body.get("revision") != len(view["turns"]):
            raise web.HTTPConflict(text="会话已有更新，请重新打开。")
        draft = body.get("draft", "")
        require(isinstance(draft, str) and len(draft) <= 16000)
        check = await asyncio.to_thread(health)
        if backend == "fastflow" and not check.get("fastflow"):
            raise web.HTTPServiceUnavailable(
                text="FastFlowLM 当前离线。请在主机启动服务，或新建 Pi LoRA 对话。"
            )
        if backend == "lora" and not check["model"]:
            raise web.HTTPServiceUnavailable(
                text="Pi LoRA 模型离线。请启动本地模型服务，再运行 python3 -B qwenpi.py check --backend lora。"
            )
        if mode == "geo" and not check["geo"]:
            raise web.HTTPServiceUnavailable(
                text="GeoNeMo 当前离线。可开启自由对话，或在主机启动 GeoNeMo。"
            )
        response = web.StreamResponse(
            headers={"Content-Type": "application/x-ndjson; charset=utf-8"}
        )
        await response.prepare(req)

        async def emit(kind, **fields):
            line = json.dumps({"type": kind, **fields}, ensure_ascii=False, allow_nan=False)
            await response.write((line + "\n").encode())

        await emit("accepted")
        try:
            # Only promote successful Pi sessions. Cancellation cannot append a partial
            # tool call, a failed reply, or half a draft to the next prompt.
            with TemporaryDirectory(dir=SESSIONS, prefix=".turn-") as temp:
                stage = Path(temp)
                if exists:
                    active = path / view["context"]
                    shutil.copyfile(active, stage / active.name)
                if mode == "draft":
                    (stage / "draft.txt").write_text(draft)
                async with asyncio.timeout(1800):
                    refs = " ".join(
                        str(step.get("result", {}).get(k, ""))
                        for previous in view["turns"][-4:]
                        for step in previous.get("tools", [])
                        for k in ("record_id", "run_id", "registered_run")
                    )[-4096:]
                    turn = await rpc(
                        stage, uid, mode, question, effort, emit, refs, backend, read_only
                    )
                (session,) = stage.glob("*.jsonl")
                if mode == "draft":
                    view["draft"] = (stage / "draft.txt").read_text()
                if req.transport is None or req.transport.is_closing():
                    return response
                path.mkdir(mode=0o700, parents=True, exist_ok=True)
                view["turns"].append(turn)
                view["updated"] = int(time.time() * 1000)
                # Alternate slots: the JSON index always points at a complete session.
                context = f"{len(view['turns']) % 2}_{uid}.jsonl"
                session.replace(path / context)
                view["context"] = context
                save(path / "view.json", view)
                await emit(
                    "done",
                    turn=turn,
                    title=view["title"],
                    draft=view.get("draft", ""),
                    updated=view["updated"],
                )
        except (ConnectionResetError, BrokenPipeError):
            return response
        except TimeoutError:
            await emit("error", message="本次请求超过 30 分钟，已停止。")
        except RuntimeError as exc:
            await emit(
                "error",
                message=str(exc)
                if str(exc).startswith(("Pi ", "工具"))
                else "Pi 服务异常，请重试。",
            )
        except (ValueError, OSError, KeyError, TypeError):
            await emit("error", message="本轮未保存，请检查本地 Pi 服务后重试。")
        await response.write_eof()
        return response


def application():
    app = web.Application(middlewares=[protect], client_max_size=160 * 1024)
    app.on_response_prepare.append(headers)
    app.router.add_get("/", file)
    app.router.add_get("/api/status", status)
    app.router.add_get("/image/{kind}/{ref}/{name}", image)
    app.router.add_post("/api/{op}", api)
    media.register(app)
    app.router.add_get("/{name}", file)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    SESSIONS.mkdir(mode=0o700, exist_ok=True)
    web.run_app(
        application(),
        host=pi.HOST,
        port=PORT,
        access_log=None,
        handler_cancellation=True,
        auto_decompress=False,
        shutdown_timeout=5,
    )
