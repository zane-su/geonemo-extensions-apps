"""Loopback client for acceptance tests, isolated from interactive sessions."""

import http.client
import json
import secrets
import subprocess
import time
from contextlib import contextmanager

from appctl import unit

from . import PORT

HOST = "127.0.0.1"
HEADERS = {"Origin": f"http://{HOST}:{PORT}", "Content-Type": "application/json"}


def pid():
    value = subprocess.check_output(
        ["systemctl", "--user", "show", "-p", "MainPID", "--value", unit("pi")], text=True
    )
    return int(value.strip() or 0)


@contextmanager
def stream(op, data=None):
    conn = http.client.HTTPConnection(HOST, PORT, timeout=1820 if op == "chat" else 10)
    try:
        conn.request(
            "POST" if data else "GET",
            "/api/" + op,
            json.dumps(data) if data else None,
            HEADERS,
        )
        res = conn.getresponse()
        if res.status != 200:
            raise RuntimeError(
                f"Pi /api/{op} HTTP {res.status} " + res.read(160).decode(errors="replace")
            )
        yield res
    finally:
        conn.close()


def status():
    with stream("status") as res:
        return json.load(res)


@contextmanager
def conversation(mode="geo", *, backend="lora", effort="low"):
    fields = {"client": secrets.token_hex(32), "id": secrets.token_hex(16)}
    revision = 0

    def ask(question, on_event=None):
        nonlocal revision
        start = time.monotonic()
        steps = 0
        first = None
        with stream(
            "chat",
            dict(
                **fields,
                question=question,
                mode=mode,
                effort=effort,
                revision=revision,
                backend=backend,
            ),
        ) as res:
            for line in res:
                event = json.loads(line)
                if event["type"] == "error":
                    raise RuntimeError(event.get("message", "Pi request failed"))
                if event["type"] == "delta" and first is None and event.get("text"):
                    first = round(1000 * (time.monotonic() - start))
                if event["type"] == "step":
                    steps += 1
                if event["type"] == "done":
                    revision += 1
                    result = event["turn"]
                    result["metrics"] = {
                        "ms": round(1000 * (time.monotonic() - start)),
                        "first_ms": first,
                        "rounds": steps,
                        "tool_count": len(result["tools"]),
                    }
                    if on_event:
                        on_event(
                            dict(
                                type="done",
                                **result["metrics"],
                                answer=result["answer"],
                            )
                        )
                    return result
                if on_event and event["type"] == "tool" and "ok" in event["tool"]:
                    on_event(dict(type="tool", **event["tool"]))
        raise RuntimeError("Incomplete Pi stream")

    try:
        yield ask
    finally:
        if revision:
            with stream("delete", fields) as res:
                res.read()


def query(question, on_event=None):
    with conversation() as ask:
        return ask(question, on_event)
