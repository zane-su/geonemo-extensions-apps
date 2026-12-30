#!/usr/bin/env python3
"""Manage the separate GeoNeMo extension services. Never start or stop the CPU platform."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

from geoext.platform import validate_core
from geoext.settings import (
    AGENT,
    API,
    BASE,
    CONFIG,
    CORE,
    CPU,
    EARTH_API,
    LOCAL,
    LOG,
    MCP,
    PI_UI,
    PY,
    REV,
    ROOT,
    RUN,
    UI,
    basic,
    save,
)

URLS = {"api": EARTH_API + "/v1/discovery", "console": UI + "/tasks", "pi": PI_UI + "/"}
GET = build_opener(ProxyHandler({}))


def execute(py, module, *args, fetch=False):
    env = basic()
    if fetch:
        for key in (
            "HTTPS_PROXY",
            "https_proxy",
            "HTTP_PROXY",
            "http_proxy",
            "NO_PROXY",
            "no_proxy",
            "SSL_CERT_FILE",
        ):
            env.pop(key, None)
            if key in os.environ:
                env[key] = os.environ[key]
    if os.environ.get("CPU_OFFLINE") == "1":
        env.update(UV_OFFLINE="1", CPU_OFFLINE="1", HF_HUB_OFFLINE="1")
    subprocess.run([py, "-Bu", "-m", module, *args], cwd=ROOT, check=True, env=env)


def serve(role):
    env = basic()
    if role == "console":
        work = (BASE / "ui/current").resolve()
        if work.parent != BASE / "ui" or (work / ".amd-ready").read_text().strip() != REV:
            raise ValueError("Build the Console first")
        env.update(
            PORT="13102",
            HOSTNAME="127.0.0.1",
            GEONEMO_SERVICES_API_URL=API,
            GEONEMO_CONSOLE_ENVIRONMENT="isolated-development",
            GEONEMO_SERVICES_GIT_SHA=REV,
            GEONEMO_AMD_WORKSPACE=str(ROOT),
            GEONEMO_CPU_WORKSPACE=str(CORE),
            NODE_ENVIRONMENT="production",
            NODE_ENV="production",
        )
        os.chdir(work)
        cmd = [BASE / "node/bin/node", "server.js"]
    else:
        cmd = [PY, "-Bu", "-m", {"pi": "piweb.server", "api": "geoext.service"}[role]]
    os.execve(cmd[0], cmd, env)


def unit(role):
    tag = hashlib.sha256(os.fsencode(ROOT)).hexdigest()[:12]
    return "geonemo-ext-" + tag + "-" + role + ".service"


def owned(role):
    data = subprocess.check_output(
        ["systemctl", "--user", "show", unit(role), "-p", "MainPID", "-p", "WorkingDirectory"],
        text=True,
    )
    row = dict(line.split("=", 1) for line in data.splitlines() if "=" in line)
    pid = int(row.get("MainPID") or 0)
    if pid and row.get("WorkingDirectory") != str(ROOT):
        raise ValueError("Foreign service with the same name")
    return pid


def ready(role):
    try:
        with GET.open(URLS[role], timeout=4) as reply:
            if reply.status != 200:
                return False
            if role == "api":
                data = json.load(reply)
                return data["upstream"] == REV and len(data["capabilities"]) == 6
            return True
    except (OSError, KeyError, ValueError):
        return False


def control(action, role):
    pid = owned(role)
    if action == "stop":
        if pid:
            if role == "api":
                with GET.open(EARTH_API + "/v1/earth-packs/runs", timeout=8) as res:
                    if any(
                        row["status"] in ("queued", "running") for row in json.load(res)["tasks"]
                    ):
                        raise RuntimeError("Wait for running extension jobs to finish")
            subprocess.run(["systemctl", "--user", "stop", unit(role)], check=True)
        print(role, "stopped")
        return
    if action == "start":
        if not pid:
            if ready(role):
                raise RuntimeError("The port is already in use by another installation")
            subprocess.run(
                [
                    "systemd-run",
                    "--user",
                    "--collect",
                    "--quiet",
                    "--unit",
                    unit(role),
                    "--working-directory",
                    str(ROOT),
                    "--property=Type=exec",
                    "--property=UMask=0077",
                    "--property=StandardOutput=append:" + str(LOG / (role + ".log")),
                    "--property=StandardError=inherit",
                    "/usr/bin/python3.12",
                    "-Bu",
                    str(ROOT / "appctl.py"),
                    "serve",
                    role,
                ],
                check=True,
            )
        for _ in range(75):
            if owned(role) and ready(role):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError(f"Check local/geo/logs/{role}.log")
    print(role, owned(role), URLS[role], "ready" if owned(role) and ready(role) else "down")


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="op", required=True)
    sub.add_parser("connect", help="Record the path of a separate CPU checkout").add_argument(
        "path", type=Path
    )
    sub.add_parser("maritime", help="Render completed platform Maritime runs").add_argument(
        "records", nargs="*"
    )
    for name in (
        "doctor",
        "stage",
        "scene",
        "gallery",
        "basemap",
        "links",
        "check",
        "mcp",
        "earth-mcp",
    ):
        sub.add_parser(name)
    for action in ("start", "stop", "status", "serve"):
        p = sub.add_parser(action)
        if action == "serve":
            p.add_argument("role", choices=list(URLS))
        else:
            p.add_argument("roles", nargs="*", metavar="SERVICE", help="api, console, pi")
    for key in (
        "examples",
        "ingest",
        "publish",
        "fetch",
        "lab",
        "annual",
        "showcase",
        "pixels",
        "coverage",
        "compare-olmo",
    ):
        sub.add_parser(key, add_help=False).add_argument("args", nargs=argparse.REMAINDER)
    # Preserve flags belonging to the individual tools.
    args = parser.parse_args(
        [sys.argv[1], "--", *sys.argv[2:]]
        if len(sys.argv) > 1
        and sys.argv[1]
        in {
            "examples",
            "ingest",
            "publish",
            "fetch",
            "lab",
            "annual",
            "showcase",
            "pixels",
            "coverage",
            "compare-olmo",
        }
        else None
    )
    if hasattr(args, "args") and args.args[:1] == ["--"]:
        args.args = args.args[1:]
    return args


def main():
    a = cli()
    os.umask(0o077)
    if a.op == "links":
        print("CPU REST", API, "CPU MCP", MCP)
        for name, link in URLS.items():
            print(name, link)
        return
    if os.geteuid() == 0 or not __debug__:
        raise RuntimeError("Use an unprivileged account without -O.")
    if LOCAL.is_symlink() or BASE.is_symlink():
        raise ValueError("Unexpected link")
    if a.op == "connect":
        path = a.path.resolve(strict=True)
        if not (path / "geoctl.py").is_file() or not (path / "geo/locks/sources.sh").is_file():
            raise ValueError("Expected a geonemo-amd-cpu checkout")
        if CONFIG.exists() and CORE != path:
            raise ValueError("This workspace is already bound. Use a fresh checkout.")
        LOCAL.mkdir(exist_ok=True)
        save(CONFIG, {"root": str(path)})
        print("Platform path saved locally")
        return
    os.chdir(ROOT)
    if a.op not in ("stop", "status"):
        validate_core()
    for d in (RUN, LOG, BASE / "home"):
        d.mkdir(exist_ok=True, parents=True)
    if a.op == "doctor":
        print("CPU workspace", CORE, "upstream", REV)
        for tag, path in (
            ("snapshot", BASE / "artifacts/core.json"),
            ("MCP", AGENT),
            ("Console", BASE / "ui/current/server.js"),
            ("Pi", LOCAL / "qwen4/pi/node/node_modules/.bin/pi"),
        ):
            print(tag, "installed" if path.exists() else "not installed")
    elif a.op == "serve":
        serve(a.role)
    elif a.op in ("start", "stop", "status"):
        roles = a.roles or (["api"] if a.op == "start" else list(URLS))
        if not set(roles) <= set(URLS):
            raise ValueError("Expected api, console or pi")
        for role in reversed(roles) if a.op == "stop" else roles:
            control(a.op, role)
    elif a.op == "maritime":
        execute(PY, "geoext.maritime", *a.records)
    elif a.op == "stage":
        execute(CPU, "geoext.platform")
        execute(PY, "geoext.scene.features")
    elif a.op == "gallery":
        execute(CPU, "geoext.lab.harbor")
    elif a.op == "basemap":
        execute(CPU, "geoext.basemap")
    elif a.op == "scene":
        execute(CPU, "geoext.scene.encoder", "images")
    elif a.op == "check":
        execute(CPU, "geoext.samples.ingest", "--check")
    elif a.op in ("mcp", "earth-mcp"):
        module = "geoext.pilink.mcp" if a.op == "mcp" else "geoext.earth.mcp"
        os.execve(
            AGENT,
            [AGENT, "-B", "-m", module],
            {
                **basic(),
                "EARTH_CLIENT": "pi",
                "PI_GEO_CONTEXT": os.environ.get("PI_GEO_CONTEXT", "{}"),
            },
        )
    else:
        py, module = {
            "pixels": (CPU, "geoext.lab.pixel_store"),
            "compare-olmo": (CPU, "geoext.lab.compare_olmo"),
            "coverage": (CPU, "geoext.lab.coverage"),
            "annual": (CPU, "geoext.lab.annual"),
            "showcase": (AGENT, "geoext.scene.showcase"),
            "examples": (PY, "geoext.cases.run"),
            "ingest": (CPU, "geoext.samples.ingest"),
            "publish": (PY, "geoext.samples.publish"),
            "fetch": (CPU, "geoext.assets"),
            "lab": (PY, "geoext.lab"),
        }[a.op]
        execute(py, module, *a.args, fetch=a.op in ("fetch", "annual") or "--prepare" in a.args)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit("GeoNeMo extensions: " + str(exc))
