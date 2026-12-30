"""Tests of admission and references without running an LLM or the inference packs."""

import asyncio
import json
import os
import unittest
from unittest.mock import patch

from . import ACTIONS, READ_TOOLS, SKILLS, config, mcp
from .permissions import LOOKUPS, explicit_read_only

UID = "ep_" + "3" * 32
ITEM = "eurosat_070"


class Bridge(unittest.TestCase):
    def setUp(self):
        self.previous = mcp.CACHE.copy()
        mcp.CACHE.clear()

    def tearDown(self):
        mcp.CACHE.clear()
        mcp.CACHE.update(self.previous)

    def test_inventory(self):
        tools = {t.name: t for t in asyncio.run(mcp.tools())}
        self.assertEqual(set(tools), set(ACTIONS))
        self.assertIn("limit", tools["sample_quality"].inputSchema["required"])
        self.assertEqual(set(SKILLS), {r.name for r in asyncio.run(mcp.resources())})
        self.assertEqual(
            config()["mcpServers"]["core"]["toolExposure"],
            {"*": "hidden", **{k: "deferred" for k in READ_TOOLS}},
        )
        self.assertNotIn("bash", tools)

    def test_query_only_scope(self):
        for q in (
            "不要重新提交任务。",
            "只查已有结果，不提交任何新任务。",
            "本轮只读查询。",
            "只读核验本机的目录",
            "只读核实水体任务",
            "不要新增任务。",
            "Don't submit new jobs.",
            "Read-only, please.",
        ):
            self.assertTrue(explicit_read_only(q), q)
        for q in (
            "不要重做质量筛选，接着分割。",
            "读完技能后创建作业",
            "请先读取样本",
            "只做命中的那一天",
        ):
            self.assertFalse(explicit_read_only(q), q)

    def test_enforced_at_dispatch_not_only_in_discovery(self):
        ctx = json.dumps({"question": "读取已有结果", "read_only": True})
        with patch.dict(os.environ, {"PI_GEO_CONTEXT": ctx}):
            self.assertEqual({t.name for t in asyncio.run(mcp.tools())}, LOOKUPS)
            with (
                patch.object(mcp, "run") as run,
                patch.object(mcp, "maritime") as sea,
                patch.object(mcp.local.app, "call_tool") as local,
            ):
                for name in set(ACTIONS) - LOOKUPS:
                    response = asyncio.run(mcp.call(name, {}))
                    self.assertTrue(response.isError)
                    self.assertIn("只读", response.structuredContent["error"])
                run.assert_not_called()
                sea.assert_not_called()
                local.assert_not_called()
            with patch.object(mcp.asyncio, "to_thread", return_value={"verified": True}) as read:
                self.assertFalse(
                    asyncio.run(mcp.call("read_skill", {"skill": "geonemo-quality"})).isError
                )
                read.assert_awaited_once_with(mcp.skill, "geonemo-quality")
        with patch.dict(
            os.environ, {"PI_GEO_CONTEXT": json.dumps({"question": "只读核查，不创建新的作业"})}
        ):
            self.assertNotIn("sample_water", {t.name for t in asyncio.run(mcp.tools())})

    def test_invalid_skill(self):
        self.assertFalse(mcp.skill("../../bad")["verified"])
        self.assertTrue(mcp.skill("geonemo-quality")["verified"])

    def test_scene_coordinate_sign(self):
        item = {"lat": 33.75325858, "lon": -118.15746223}
        data = {"display": "scene_gallery", "groups": [{"items": [item]}]}
        copy = mcp.compact(data)["groups"][0]["items"][0]
        self.assertEqual(copy["chip_center"], "33.75326°N, 118.15746°W")
        self.assertEqual(copy["lon"], item["lon"])
        self.assertNotIn("chip_center", item)

    def test_explicit_rerun(self):
        for q in [
            "不要重新检测",
            "只查结果",
            "给我上次重算的结果，不提交",
            "read only",
        ]:
            self.assertFalse(mcp.explicit_rerun(q))
        self.assertTrue(mcp.explicit_rerun("请重新跑一遍光学检测。"))

    def test_parent_and_duplicate(self):
        found = {
            "verified": True,
            "status": "succeeded",
            "run_id": UID,
            "selection": [ITEM],
            "dataset": "eurosat",
        }
        args = {"dataset": "eurosat", "limit": 1, "model": "visual"}
        with patch.object(mcp.earth, "rpc", return_value=found) as rpc:
            value = mcp.run("sample_quality", args)
            self.assertEqual(value["references"][0]["ref"], UID + ":1")
            self.assertTrue(mcp.run("sample_quality", args)["reused_in_turn"])
            rejected = mcp.run("sample_rank", {"dataset": "eurosat", "target": ITEM})
            self.assertFalse(rejected["verified"])
            self.assertIn(UID + ":1", rejected["error"])
            rpc.assert_called_once()
        query = {"dataset": "eurosat", "target": UID + ":1", "model": "dinov3", "k": 3}
        with patch.object(mcp.earth, "rpc", return_value={"verified": False}) as rpc:
            mcp.run("sample_rank", query)
            rpc.assert_called_once_with("sample_rank", query)

    def test_cancel_requires_pi_and_user(self):
        with patch.object(mcp, "gateway") as get:
            g = get.return_value
            g.states = {}
            with self.assertRaises(ValueError):
                mcp.maritime(mcp.CANCEL, {"run_id": "123"})
            g.rpc.assert_not_called()
