"""Contracts and scope checks for registered datasets. Runs in the shared MCP environment."""

import unittest
from unittest.mock import patch

from pydantic import ValidationError

from . import asset, dataset, query
from .contracts import Rank, Search, resolve

UPSTREAM = "ep_" + "f" * 32


def parent(key="levir", operation="sample_screen"):
    d = dataset(key)
    ids = [r["sample_id"] for r in d["rows"][:2]]
    return {
        "kind": "benchmark",
        "status": "succeeded",
        "earth": {
            "dataset": key,
            "version": d["version"],
            "operation": operation,
            "selection": ids,
            "frames": [{"id": ids[0], "pixels": 0}, {"id": ids[1], "pixels": 1}],
        },
    }


class Samples(unittest.TestCase):
    def test_intersection_and_paging(self):
        d = dataset("eurosat")
        page = query(d, {"split": "val", "label": "Industrial", "offset": 1, "limit": 1})
        self.assertEqual(page["total"], 2)
        self.assertEqual([r["sample_id"] for r in page["items"]], ["eurosat_079"])
        self.assertEqual(query(d, {"region": "India"})["total"], 0)

    def test_unlabeled_remains_visible(self):
        results = query(dataset("flood"), {"labeled": False})
        self.assertEqual([r["name"] for r in results["items"]], ["Ghana_5079"])

    def test_scope(self):
        d = dataset("eurosat")
        args = {"dataset": "eurosat", "model": "dinov3", "target": "validation"}
        s = resolve("sample_rank", args)
        self.assertEqual(s["samples"], [r["sample_id"] for r in d["rows"] if r["split"] == "val"])
        self.assertEqual(s["version"], d["version"])
        with self.assertRaises(ValueError):
            resolve("sample_rank", dict(args, target="all"))
        with self.assertRaises(ValueError):
            resolve("sample_rank", dict(args, target="levir_001"))
        with self.assertRaises(ValueError):
            resolve("sample_screen", {"dataset": "eurosat", "model": "dinov3"})

    def test_no_paths_or_uploads(self):
        for options in [
            {"limit": 49},
            {"sample_id": "../a"},
            {"version": "latest"},
            {"file": "/tmp"},
            {"offset": -1},
            {"labeled": 1},
        ]:
            with self.assertRaises(ValidationError):
                Search(dataset="eurosat", **options)
        with self.assertRaises(ValidationError):
            Rank(dataset="levir", target="all", model="dinov3", k=100)
        with self.assertRaises(ValueError):
            asset(dataset("levir"), "../eurosat_001.png")
        with self.assertRaises(ValueError):
            dataset("../x", "a" * 64)

    def test_water_and_region(self):
        args = {"dataset": "flood", "model": "ndwi", "target": "region:India"}
        self.assertEqual(resolve("sample_water", args)["samples"], ["flood_003", "flood_004"])
        for opts in [{"dataset": "levir"}, {"model": "sam3"}, {"target": "region:Missing"}]:
            with self.assertRaises(ValueError):
                resolve("sample_water", {**args, **opts})

    def test_required_box_and_bounds(self):
        args = {
            "dataset": "eurosat",
            "model": "sam",
            "prompt": "0,0,64,64",
            "target": "eurosat_070",
        }
        self.assertEqual(resolve("sample_segment", args)["samples"], ["eurosat_070"])
        for opts in [
            {"prompt": "0,0,65,64"},
            {"prompt": "ship"},
            {"prompt": "upstream_box"},
            {"target": "all"},
        ]:
            with self.assertRaises(ValueError):
                resolve("sample_segment", {**args, **opts})

    def test_provenance_and_ranking(self):
        record = parent()
        args = {"dataset": "levir", "model": "sam3", "prompt": "ship", "target": UPSTREAM}
        with patch("geoext.samples.contracts.task", return_value=record):
            group = resolve("sample_segment", args)
            self.assertEqual(group["parents"], [UPSTREAM])
            self.assertEqual(group["samples"], ["levir_001", "levir_002"])
            self.assertEqual(
                resolve("sample_segment", dict(args, target=UPSTREAM + ":2"))["samples"],
                ["levir_002"],
            )
            for opts in [
                {"target": UPSTREAM + ":0"},
                {"target": UPSTREAM + ":3"},
                {"dataset": "flood"},
                {"prompt": "upstream_box"},
            ]:
                with self.assertRaises(ValueError):
                    resolve("sample_segment", {**args, **opts})
            record["earth"]["version"] = "0" * 64
            with self.assertRaises(ValueError):
                resolve("sample_segment", args)

    def test_no_box_from_empty_mask(self):
        args = {
            "dataset": "flood",
            "model": "sam",
            "prompt": "upstream_box",
            "target": UPSTREAM + ":2",
        }
        with patch("geoext.samples.contracts.task", return_value=parent("flood", "sample_water")):
            self.assertEqual(resolve("sample_segment", args)["samples"], ["flood_002"])
            with self.assertRaises(ValueError):
                resolve("sample_segment", dict(args, target=UPSTREAM + ":1"))


class QualitySelection(unittest.TestCase):
    def test_qa_constraints(self):
        from .contracts import Quality

        for p in (
            dict(max_cloud=101),
            dict(max_shadow=-1),
            dict(min_radar=float("nan")),
            dict(limit=49),
            dict(path="../"),
            dict(max_cloud="5"),
        ):
            with self.assertRaises(ValidationError):
                Quality(dataset="flood", model="optical", **p)
        with self.assertRaises(ValueError):
            resolve("sample_quality", dict(dataset="eurosat", model="optical"))
        with self.assertRaises(ValueError):
            resolve(
                "sample_quality", dict(dataset="flood", model="optical", max_cloud=5, min_cloud=80)
            )

    def test_qa_unknown_and_split(self):
        from .quality import assess

        d = dataset("eurosat")
        self.assertEqual(query(d, dict(max_cloud=100))["total"], 0)
        self.assertEqual(query(d, dict(order_by="optical"))["total"], 0)
        a = assess(d, dict(model="visual", limit=48))
        self.assertFalse(
            set(a["samples"]) & {r["sample_id"] for r in d["rows"] if r["split"] == "test"}
        )
        with self.assertRaises(ValueError):
            assess(d, dict(model="visual", split="test"))

    def test_qa_populations(self):
        from .quality import assess

        d = dataset("floodplus")
        self.assertFalse(
            {r["name"] for r in dataset("flood")["rows"]} & {r["name"] for r in d["rows"]}
        )
        args = dict(model="optical", min_clear=90, max_cloud=5, labeled=True, limit=48)
        spec = assess(d, args)
        self.assertEqual((spec["examined"], spec["eligible"], len(spec["samples"])), (81, 31, 31))
        page = query(d, dict(args, order_by="optical", offset=1, limit=5))
        self.assertEqual([r["sample_id"] for r in page["items"]], spec["samples"][1:6])
        self.assertEqual(assess(dict(rows=list(reversed(d["rows"]))), args), spec)
        self.assertEqual(
            assess(dataset("flood"), dict(model="radar", min_radar=99, min_cloud=70))["eligible"], 2
        )

    def test_qa_limit(self):
        from .quality import assess

        d = dataset("floodplus")
        p = parent("floodplus", "sample_quality")
        p["earth"]["selection"] = assess(
            d, dict(model="optical", max_cloud=5, min_clear=90, limit=48)
        )["samples"]
        args = dict(dataset="floodplus", model="sam3", target=UPSTREAM, prompt="water")
        with patch("geoext.samples.contracts.task", return_value=p):
            self.assertEqual(resolve("sample_segment", args)["samples"], p["earth"]["selection"])
            with self.assertRaises(ValueError):
                resolve("sample_segment", dict(args, target="all"))
            with self.assertRaises(ValueError):
                resolve("sample_segment", dict(args, dataset="flood"))
            with self.assertRaises(ValueError):
                resolve("sample_segment", dict(args, prompt="upstream_box"))
