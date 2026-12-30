"""Exercise the web API with a temporary store and no real inference."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aiohttp.test_utils import TestClient, TestServer

from . import server

HOST = "127.0.0.1:17861"
HEADERS = {"Host": HOST, "Origin": "http://" + HOST}
BASE = {
    "client": "b" * 64,
    "id": "a" * 32,
    "mode": "geo",
    "question": "查样本",
    "effort": "low",
    "revision": 0,
}


class Web(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        for p in [
            patch.object(server, "SESSIONS", Path(self.temp.name)),
            patch.object(server, "health", lambda: {"model": True, "geo": True}),
            patch.object(server, "LOCK", asyncio.Lock()),
        ]:
            p.start()
            self.addCleanup(p.stop)
        self.client = TestClient(TestServer(server.application()))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def post(self, op="chat", headers=None, **args):
        return await self.client.post(
            "/api/" + op,
            headers=HEADERS if headers is None else headers,
            json={**BASE, **args},
        )

    async def test_source(self):
        for extra in [
            {"Host": HOST},
            dict(HEADERS, Origin="null"),
            dict(HEADERS, Host="fake.invalid"),
            {**HEADERS, "Sec-Fetch-Site": "cross-site"},
        ]:
            self.assertEqual((await self.post(headers=extra)).status, 403)
        self.assertEqual((await self.post("list")).status, 200)
        self.assertEqual((await self.post("rpc")).status, 404)

    async def test_scope(self):
        for fields in [
            {"mode": "code"},
            {"question": "/login"},
            {"question": "!pwd"},
            {"id": "../../"},
            {"client": "unknown"},
            {"effort": "unlimited"},
            {"backend": "http://127.0.0.1:8080"},
            {"backend": "hip"},
            {"backend": []},
            {"read_only": "false"},
            {"mode": "draft", "read_only": True},
        ]:
            self.assertEqual((await self.post(**fields)).status, 400)
        with self.assertRaises(ValueError):
            server.preview("run", "not-a-task", "0")
        with self.assertRaises(ValueError):
            server.preview("sample", "current", "unknown.json")

    async def test_backend_pinning(self):
        choices = []

        async def good(
            folder, uid, mode, question, effort, emit, refs="", backend="lora", read_only=False
        ):
            choices.append(backend)
            session = next(folder.glob("*.jsonl"), folder / "session.jsonl")
            session.write_text("saved")
            return {"answer": "verified", "backend": backend}

        def amd_only():
            return {"model": False, "fastflow": True, "geo": True}

        with patch.object(server, "rpc", good), patch.object(server, "health", amd_only):
            offline = await self.post()
            self.assertEqual(offline.status, 503)
            self.assertIn("qwenpi.py check --backend lora", await offline.text())
            for rev in (0, 1):
                response = await self.post(backend="fastflow", revision=rev)
                self.assertEqual(
                    json.loads((await response.text()).splitlines()[-1])["type"], "done"
                )
            self.assertEqual(choices, ["fastflow", "fastflow"])
            self.assertEqual((await (await self.post("open")).json())["backend"], "fastflow")
            self.assertEqual((await (await self.post("list")).json())[0]["backend"], "fastflow")
            self.assertEqual((await self.post(revision=2)).status, 409)
        self.assertEqual((await self.post(backend="fastflow", revision=2)).status, 503)

    async def test_read_only_is_bound_to_current_turn(self):
        seen = []

        async def good(
            folder, uid, mode, question, effort, emit, refs="", backend="lora", read_only=False
        ):
            seen.append(read_only)
            next(folder.glob("*.jsonl"), folder / "session.jsonl").write_text("saved")
            return {"answer": "ok", "read_only": read_only}

        with patch.object(server, "rpc", good):
            for i, fields in enumerate(
                [
                    {"question": "只查已有结果，不提交任何新任务。"},
                    {"question": "对这批影像做分割，不要重做质量筛选。"},
                    {"question": "查看已有计算结果", "read_only": True},
                    {"question": "从 GeoNeMo 取结果。不要重新提交任务。", "read_only": False},
                ]
            ):
                response = await self.post(revision=i, **fields)
                self.assertEqual(
                    json.loads((await response.text()).splitlines()[-1])["type"], "done"
                )
        self.assertEqual(seen, [True, False, True, True])

    async def test_isolation_and_cancel(self):
        async def good(
            folder, uid, mode, question, effort, emit, refs="", backend="lora", read_only=False
        ):
            (folder / "session.jsonl").write_text("private context")
            self.assertEqual(backend, "lora")
            return {"answer": "done"}

        async def bad(folder, *args):
            next(folder.glob("*.jsonl")).write_text("interrupted")
            raise RuntimeError("Pi 中止")

        with patch.object(server, "rpc", good):
            r = await self.post()
            self.assertEqual(json.loads((await r.text()).splitlines()[-1])["type"], "done")
        self.assertEqual((await self.post("open", client="c" * 64)).status, 404)
        self.assertEqual((await self.post("delete", client="c" * 64)).status, 404)
        legacy = next(Path(self.temp.name).glob("*/*/view.json"))
        doc = json.loads(legacy.read_text())
        doc.pop("backend")
        legacy.write_text(json.dumps(doc))
        self.assertEqual((await (await self.post("open")).json())["backend"], "lora")
        self.assertEqual((await self.post()).status, 409)
        self.assertEqual((await self.post(mode="chat", revision=1)).status, 409)
        self.assertEqual((await self.post(backend="fastflow", revision=1)).status, 409)
        self.assertEqual((await self.post(backend="fastflow", id="f" * 32)).status, 503)
        with patch.object(server, "rpc", bad):
            r = await self.post(revision=1)
            self.assertEqual(json.loads((await r.text()).splitlines()[-1])["type"], "error")
        kept = next(Path(self.temp.name).glob("*/*/*.jsonl"))
        self.assertEqual(kept.read_text(), "private context")
        r = await self.post("open")
        data = await r.json()
        self.assertNotIn("private context", str(data))
        self.assertEqual(len(data["turns"]), 1)
        self.assertEqual((await self.post("delete")).status, 200)
        self.assertFalse(kept.exists())
