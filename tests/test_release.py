"""Source-only invariants. No local platform, GPU, network or Python wheels required."""

import ast
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import qwenpi
from geoext.assets import GROUPS, PINS
from geoext.earth import NAMES, SKILLS, run_dir
from geoext.earth.registration import PARTS
from geoext.maritime import RECORDS
from geoext.pilink import ACTIONS, EARTH, LOCAL, REMOTE, SEA, SUBMIT, config
from geoext.pilink.permissions import LOOKUPS, restricted
from geoext.platform import copy_verified
from geoext.settings import API, CORE, EARTH_API, MCP, PI_UI, READ_TOOLS, ROOT, UI, basic, save


class ReleaseTests(unittest.TestCase):
    def test_checkout(self):
        self.assertNotEqual(CORE, ROOT)
        self.assertNotIn(CORE, ROOT.parents)
        endpoints = [API, MCP, EARTH_API, UI, PI_UI]
        self.assertEqual(len(set(endpoints)), 5)
        for url in endpoints:
            self.assertTrue(url.startswith("http://127.0.0.1:"))
        links = subprocess.check_output(
            [sys.executable, "-B", "appctl.py", "links"], cwd=ROOT, text=True
        )
        for url in endpoints:
            self.assertIn(url, links)

    def test_local_copy(self):
        with tempfile.TemporaryDirectory() as td:
            work = Path(td).resolve()
            path = work / "row"
            dst = work / "version" / "row"
            path.write_bytes(b"registered")
            expected = hashlib.sha256(path.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                copy_verified(path, dst, "0" * 64)
            self.assertFalse(dst.exists())
            self.assertEqual(copy_verified(path, dst, expected), expected)
            self.assertEqual(copy_verified(path, dst, expected), expected)
            path.write_bytes(b"different")
            with self.assertRaises(ValueError):
                copy_verified(path, dst)
            self.assertEqual(dst.read_bytes(), b"registered")
            alias = work / "alias"
            alias.symlink_to(dst)
            with self.assertRaises(ValueError):
                copy_verified(alias, work / "copy")
            with self.assertRaises(ValueError):
                save(alias, {})

    def test_receipt_failure_is_atomic(self):
        with tempfile.TemporaryDirectory() as td:
            f = Path(td) / "proof.json"
            save(f, {"valid": True})
            with self.assertRaises(ValueError):
                save(f, {"confidence": float("nan")})
            self.assertEqual(json.loads(f.read_text()), {"valid": True})
            self.assertEqual([f], list(f.parent.iterdir()))

    def test_registry(self):
        self.assertEqual(len(PARTS), 5)
        self.assertEqual(len(RECORDS), 6)
        yaml = (ROOT / "geoext/lab/parts.yaml").read_text()
        for name, module in zip(NAMES, PARTS, strict=True):
            self.assertIn(f"module: {module}", yaml)
            text = ROOT.joinpath(*module.split(".")).with_suffix(".py").read_text()
            self.assertIn(f'register_online(registry, "{name}")', text)
            self.assertIn("earth_" + name, EARTH)
        for name in (*NAMES, "quality", "samples"):
            skill = SKILLS / f"geonemo-{name}" / "SKILL.md"
            self.assertTrue(skill.read_text().startswith(f"---\nname: geonemo-{name}\n"))
        for invalid in ("../run", "ep_" + "a" * 31, "ep_" + "/" * 32, 1):
            with self.assertRaises(ValueError):
                run_dir(invalid)

    def test_tool_scope(self):
        self.assertEqual(
            (len(EARTH), len(SEA), len(LOCAL), len(ACTIONS), len(REMOTE)), (15, 11, 10, 38, 8)
        )
        self.assertEqual(len(LOOKUPS), 23)
        self.assertLessEqual(LOOKUPS, ACTIONS.keys())
        self.assertFalse(SUBMIT & LOOKUPS)
        self.assertFalse(
            {"geonemo_example", "vessel_detection_cancel", "vessel_detection_render_report"}
            & LOOKUPS
        )
        servers = config()["mcpServers"]
        self.assertEqual(set(servers), {"core", "geonemo"})
        self.assertEqual(servers["core"]["url"], MCP)
        self.assertEqual(
            servers["core"]["toolExposure"],
            {"*": "hidden", **dict.fromkeys(READ_TOOLS, "deferred")},
        )
        self.assertEqual(servers["geonemo"]["args"], ["-B", "-m", "geoext.pilink.mcp"])
        for item in ["bad-json", '{"read_only":true}', '{"question":"只读查询，禁止提交作业"}']:
            with patch.dict(os.environ, PI_GEO_CONTEXT=item):
                self.assertTrue(restricted())
        with patch.dict(os.environ, PI_GEO_CONTEXT='{"question":"请处理两张影像"}'):
            self.assertFalse(restricted())

    def test_no_credentials_in_profiles(self):
        with (
            patch.dict(os.environ, {"AWS_SECRET_ACCESS_KEY": "not-for-the-worker"}),
            patch.object(qwenpi, "key", return_value="test-placeholder"),
        ):
            self.assertNotIn("AWS_SECRET_ACCESS_KEY", basic())
            for backend in ("lora", "fastflow"):
                self.assertNotIn("test-placeholder", json.dumps(qwenpi.files(backend)))
                cmd, env = qwenpi.pi_command("geo", backend=backend)
                self.assertIn("--no-builtin-tools", cmd)
                self.assertIn("--no-extensions", cmd)
                self.assertNotIn("AWS_SECRET_ACCESS_KEY", env)
                self.assertEqual("QWEN_PI_KEY" in env, backend == "lora")
                self.assertEqual("FASTFLOW_LOCAL" in env, backend == "fastflow")
        self.assertNotEqual(qwenpi.workdir("lora"), qwenpi.workdir("fastflow"))

    def test_assets(self):
        self.assertEqual(set(PINS), set().union(*GROUPS.values()) - {"scene"})
        self.assertEqual(len([p for p in PINS.values() if p["folder"].startswith("datasets/")]), 6)
        for key, p in PINS.items():
            self.assertGreater(p["bytes"], 0)
            if key == "sam3":
                entries = p["authorized_files"]
                self.assertEqual(len(entries), p["files"])
                self.assertEqual(sum(row[0] for row in entries.values()), p["bytes"])
                self.assertTrue(all(Path(n).name == n for n in entries))
            else:
                self.assertRegex(p["manifest_sha256"], "^[a-f0-9]{64}$")

    def test_rgb_demo(self):
        from examples.demo_rgb import make

        with tempfile.TemporaryDirectory() as td:
            root = Path(td).resolve()
            dest = make(root)
            manifest = (dest / "manifest.json").read_bytes()
            rows = json.loads(manifest)["samples"]
            self.assertEqual([r["split"] for r in rows], ["train"] * 6 + ["val"] * 2)
            self.assertEqual(len({r["sha256"] for r in rows}), 8)
            for row in rows:
                raw = (dest / row["image"]).read_bytes()
                self.assertEqual(hashlib.sha256(raw).hexdigest(), row["sha256"])
            with self.assertRaises(ValueError):
                make(root)
            self.assertEqual((dest / "manifest.json").read_bytes(), manifest)

    def test_source_compiles(self):
        for name in ("geoext", "piweb", "amdflow", "scripts", "tests", "examples"):
            for path in (ROOT / name).rglob("*.py"):
                ast.parse(path.read_text(), filename=str(path))
        for path in (ROOT / "scripts").glob("*.sh"):
            subprocess.run(["bash", "-n", path], check=True)


if __name__ == "__main__":
    unittest.main()
