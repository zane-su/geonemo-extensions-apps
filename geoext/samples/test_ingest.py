"""Local ingest, version recovery and rejection tests. Never write to the active registry."""

import sys
import unittest
from contextlib import ExitStack, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np
from PIL import Image

import geoext.samples as registry
from geoext.lab import save, sha

from . import ingest


class Ingestion(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        tmp = Path(stack.enter_context(TemporaryDirectory()))
        store = tmp / "registry"
        for mod in (registry, ingest):
            stack.enter_context(patch.object(mod, "STORE", store))
            stack.enter_context(patch.object(mod, "CURRENT", store / "active.json"))
        stack.enter_context(patch.object(ingest, "DATA", tmp))
        stack.enter_context(patch.object(ingest.subprocess, "run", self.encode))
        stack.enter_context(redirect_stdout(StringIO()))
        self.root = tmp / "tiny"
        self.root.mkdir()
        image = self.root / "sample.png"
        Image.new("RGB", (24, 24), (10, 45, 250)).save(image)
        self.item = {"name": "item-1", "image": image.name, "sha256": sha(image), "label": "sea"}
        self.write()
        self.addCleanup(registry.snapshot.cache_clear)

    def write(self):
        save(self.root / "manifest.json", {"dataset": "tiny", "samples": [self.item]})

    @staticmethod
    def encode(argv, check):
        model, tmp = argv[-2:]
        folder = Path(tmp)
        np.save(folder / (model + ".npy"), np.array([[1, 0]], dtype=np.float32))
        save(folder / (model + ".json"), {"dimension": 2, "revision": "unit-test"})

    def cli(self, *args):
        with patch.object(sys, "argv", ["ingest", *args, "tiny"]):
            ingest.main()

    def test_rollback(self):
        self.cli()
        v = registry.active()["tiny"]
        self.item["label"] = "coast"
        self.write()
        self.cli()
        newer = registry.active()["tiny"]
        self.assertNotEqual(newer, v)
        self.cli("--versions")
        self.cli("--activate", v)
        self.assertEqual(registry.dataset("tiny")["rows"][0]["label"], "sea")
        self.assertEqual(registry.dataset("tiny", newer)["rows"][0]["label"], "coast")
        self.cli("--check")

    def test_bad_source_cannot_change_version(self):
        self.cli()
        v = registry.active()
        for key, value in (
            ("sha256", "f" * 64),
            ("image", "../sample.png"),
            ("image", str(self.root / "sample.png")),
            ("boxes_xyxy", [[0, 0, 25, 15]]),
        ):
            old = self.item.copy()
            self.item[key] = value
            self.write()
            with self.assertRaises(ValueError):
                self.cli()
            self.item = old
            self.assertEqual(registry.active(), v)

    def test_corrupt_snapshot_not_activated(self):
        self.cli()
        old = registry.active()["tiny"]
        self.item["label"] = "water"
        self.write()
        self.cli()
        current = registry.active()
        (registry.base("tiny", old) / "tiny_001.png").write_bytes(b"corrupt")
        with self.assertRaises(ValueError):
            self.cli("--activate", old)
        self.assertEqual(registry.active(), current)


class PixelQuality(unittest.TestCase):
    def test_cloud_denominators(self):
        from .quality_cpu import metrics

        m = metrics(np.array([[0, 1, 2, 3, 255]], dtype=np.uint8))
        self.assertEqual(
            [m[k] for k in ("valid_pct", "clear_pct", "cloud_pct", "shadow_pct")], [80, 20, 50, 25]
        )
        m = metrics(np.array([[255]], dtype=np.uint8))
        self.assertIsNone(m["cloud_pct"])
        self.assertEqual(m["clear_pct"], 0)
        with self.assertRaises(ValueError):
            metrics(np.array([[4]]))

    def test_rgb_is_not_cloud_estimate(self):
        from .quality_cpu import measure

        q = measure({"rgb": np.full((16, 16, 3), 255, dtype=np.uint8)})
        self.assertEqual((q["clipped_pct"], q["sharpness"]), (100, 0))
        self.assertNotIn("cloud_pct", q)
