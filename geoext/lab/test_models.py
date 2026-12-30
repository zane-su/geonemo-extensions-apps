"""Check outputs for SAM 3 and OlmoEarth 1.3."""

import unittest

import numpy as np

from . import RESULTS, read, sha
from .compare_olmo import EXAMPLE


class UpgradeTests(unittest.TestCase):
    def test_olmo13(self):
        with np.load(EXAMPLE / "olmoearth.npz", allow_pickle=False) as old:
            valid = old["valid"].repeat(4, axis=1).repeat(4, axis=2)
        for stem, ok in [("olmoearth-v13", valid), ("olmoearth-v13-joint", valid.any(axis=0))]:
            path = EXAMPLE / (stem + ".npz")
            doc = read(path.with_suffix(".json"))
            self.assertEqual(doc["summary"]["sha256"], sha(path))
            self.assertEqual(doc["summary"]["model"], "allenai/OlmoEarth-v1_3-Base")
            with np.load(path, allow_pickle=False) as data:
                np.testing.assert_array_equal(data["valid"], ok)
                a = data["features"]
                self.assertEqual(a.shape, (*ok.shape, 128))
                self.assertTrue(np.isfinite(a).all() and (np.linalg.norm(a[ok], axis=1) > 0).all())
                self.assertFalse(a[~ok].any())
                self.assertGreater(np.std(a[ok], axis=0).mean(), 1e-4)

    def test_area(self):
        doc = read(RESULTS / "olmoearth-replay.json")
        self.assertEqual(sha(RESULTS / "olmoearth-replay.npz"), doc["sha256"])
        with np.load(RESULTS / "sam.npz", allow_pickle=False) as ref:
            truth = np.stack([ref[day][0] for day in doc["dates"][1:]])
        with np.load(RESULTS / "olmoearth-replay.npz", allow_pickle=False) as z:
            for method, rows in doc["results"].items():
                for budget, r in rows.items():
                    a = z[method + "_" + budget]
                    np.testing.assert_array_equal(a.sum(axis=(1, 2)), np.full(4, int(budget)))
                    np.testing.assert_allclose(
                        (a & truth).sum(axis=(1, 2)) / (a | truth).sum(axis=(1, 2)), r["iou"]
                    )
                    self.assertAlmostEqual(np.mean(r["iou"]), r["mean"])

    def test_sam3(self):
        doc = read(RESULTS / "sam3.json")
        self.assertEqual(sha(RESULTS / "sam3.npz"), doc["sha256"])
        self.assertEqual(len(doc["rows"]), 5)
        with (
            np.load(RESULTS / "sam3.npz", allow_pickle=False) as masks,
            np.load(RESULTS / "sam.npz", allow_pickle=False) as old,
        ):
            for row in doc["rows"]:
                day = row["day"]
                m = masks[day]
                self.assertEqual(m.shape, (5, 128, 128))
                self.assertEqual(m.dtype, np.bool_)
                np.testing.assert_array_equal(m[0], old[day][0])
                self.assertEqual(
                    m.sum(axis=(1, 2)).tolist(),
                    [row["rule_pixels"], *row["mask_pixels"], row["text_pixels"]],
                )
                instances = masks[day + "_instances"]
                self.assertEqual(instances.shape, (row["text_instances"], 128, 128))
                self.assertEqual(len(row["text_scores"]), len(instances))
                np.testing.assert_array_equal(instances.any(axis=0), m[4])
                self.assertTrue(
                    all(doc["concept_threshold"] < score <= 1 for score in row["text_scores"])
                )
