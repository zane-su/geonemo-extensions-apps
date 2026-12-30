"""Optional client for the existing local Qwen vision endpoint. No model installer."""

import http.client
import json
import os
from pathlib import Path

from geoext.settings import LOCAL

CONFIG = LOCAL / "providers.json"
HOST = "127.0.0.1"
REVISION = "9bf175881f7277a5721b020e78d42b0983b07cb1"
MODEL = "qwen4-35b-a3b"


def parameters():
    if CONFIG.is_symlink():
        raise ValueError("Unexpected endpoint configuration link")
    return json.loads(CONFIG.read_text()) if CONFIG.exists() else {}


def key_file(name, default):
    value = Path(parameters().get(name + "_key_file", default))
    if not value.is_absolute():
        raise ValueError("Expected an absolute credential file path")
    return value


def credential(file):
    if (
        file.is_symlink()
        or not file.is_file()
        or file.stat().st_uid != os.getuid()
        or file.stat().st_mode & 0o077
    ):
        raise ValueError("Expected a private regular key file owned by this account (chmod 600)")
    value = file.read_text().strip()
    if not value or not value.isascii() or not value.isprintable():
        raise ValueError("Invalid local credential file")
    return value


KEY = key_file("vision", LOCAL / "qwen4/private/api.key")
PORT = parameters().get("vision_port", 8080)


class ApiError(RuntimeError):
    def __init__(self, status, body):
        self.status = status
        super().__init__(f"HTTP {status} {body[:500]}")


def request(path, data=None, *, token=None, timeout=240, on_data=None):
    """Use loopback directly, without shelling out, forwarding redirects or using a proxy."""
    headers = {"Content-Type": "application/json"}
    if token is None:
        token = credential(KEY)
    if token:
        headers["Authorization"] = "Bearer " + token
    conn = http.client.HTTPConnection(HOST, PORT, timeout=timeout)
    try:
        body = json.dumps(data, ensure_ascii=False).encode() if data is not None else None
        conn.request("POST" if data is not None else "GET", path, body, headers)
        res = conn.getresponse()
        if res.status != 200:
            raise ApiError(res.status, res.read(2048).decode(errors="replace"))
        if on_data is None:
            return json.load(res)
        for line in res:
            if not line.startswith(b"data:"):
                continue
            event = line[5:].strip()
            if event == b"[DONE]":
                return
            chunk = json.loads(event)
            if "error" in chunk:
                raise RuntimeError(str(chunk["error"]))
            on_data(chunk)
        raise RuntimeError("流式回复中断")
    finally:
        conn.close()


def template_options(effort):
    # b13085 injects enable_thinking=true unless explicitly overridden.
    if effort == "off":
        return {"enable_thinking": False}
    return {"enable_thinking": True, "reasoning_effort": effort}
