"""Tests for the multi-sensor snapshots and the read-only query contract."""

import unittest
from unittest.mock import patch

from pydantic import ValidationError

from . import dataset, query
from .contracts import Profile, resolve
from .profile import profile, summarize


class Multi(unittest.TestCase):
    def test_profile_support(self):
        for name in ("floodplus", "flood", "eurosat", "levir"):
            with self.assertRaises(ValueError):
                Profile(dataset=name, target=name + "_001")
        for name in ("pastis", "cloudsen"):
            self.assertEqual(Profile(dataset=name, target=name + "_001").dataset, name)

    def test_coverage(self):
        for name, sites, count in [("pastis", 40, 160), ("cloudsen", 37, 185)]:
            d = dataset(name)
            self.assertEqual((d["timeseries"]["sites"], d["size"]), (sites, count))
            self.assertNotIn("sample_water", d["capabilities"])
            self.assertEqual(len({(r["scene"], r["split"]) for r in d["rows"]}), sites)
            with self.assertRaises(ValueError):
                resolve("sample_water", dict(dataset=name, target="all", model="ndwi"))
            with self.assertRaises(ValueError):
                resolve("sample_quality", dict(dataset=name, model="optical", split="test"))
        self.assertEqual(
            dataset("pastis")["timeseries"]["observations"],
            {"S2": 1880, "S1A": 2779, "S1D": 2790},
        )
        self.assertNotIn("radar", dataset("cloudsen")["capabilities"]["sample_quality"])

    def test_date_and_paging(self):
        x = profile("pastis", "pastis_025", limit=0, min_clear=90)
        self.assertEqual(
            [x["series"][s]["summary"]["count"] for s in ["S2", "S1A", "S1D"]],
            [20, 65, 70],
        )
        self.assertEqual(x["source_counts"]["S2"], 43)
        self.assertEqual(x["ndvi_peak_support"]["date"], "2019-04-12")
        self.assertFalse(x["ndvi_peak_support"]["coverage_under_90"])
        self.assertTrue(profile("pastis", "pastis_025")["ndvi_peak_support"]["coverage_under_90"])
        self.assertEqual(x["series"]["S2"]["observations"], [])
        self.assertEqual(
            profile("pastis", "pastis_026", min_clear=90, offset=1)["series"]["S2"]["summary"],
            x["series"]["S2"]["summary"],
        )
        single = profile("pastis", "pastis_025", sensor="S2", start="2019-04-12", end="2019-04-12")
        self.assertEqual(single["series"]["S2"]["summary"]["count"], 1)
        self.assertEqual(len(query(dataset("pastis"), {"scene": x["scene"]})["items"]), 4)

    def test_no_wrong_sources(self):
        for args in [
            dict(dataset="pastis", target="cloudsen_168"),
            dict(dataset="pastis", target="pastis_025", sensor="S1A", min_clear=10),
            dict(dataset="cloudsen", target="cloudsen_168", sensor="S1A"),
            dict(dataset="eurosat", target="eurosat_079"),
            dict(dataset="pastis", target="../path"),
            dict(dataset="pastis", target="pastis_025", start="2020-02-31"),
        ]:
            with self.assertRaises(ValueError):
                profile(**args)
        for field in [
            {"limit": 97},
            {"offset": -1},
            {"url": "ignored"},
            {"min_clear": 101},
            {"sensor": "SPOT"},
        ]:
            with self.assertRaises(ValidationError):
                Profile(dataset="pastis", target="pastis_025", **field)

    def test_upstream(self):
        run = "ep_" + "a" * 32
        t = dict(
            status="succeeded",
            kind="benchmark",
            earth=dict(
                dataset="pastis",
                version=dataset("pastis")["version"],
                selection=["pastis_025"],
            ),
        )
        with patch("geoext.samples.profile.task", return_value=t):
            rec = profile("pastis", run + ":1")
            self.assertEqual((rec["parent"], rec["sample_id"]), (run, "pastis_025"))
            for key, rank, version in [
                ("pastis", ":0", None),
                ("cloudsen", ":1", None),
                ("pastis", ":1", "0" * 64),
                ("pastis", "", None),
            ]:
                with self.assertRaises(ValueError):
                    profile(key, run + rank, version=version)

    def test_empty_and_cloud(self):
        self.assertEqual(summarize([]), {"count": 0})
        x = profile("cloudsen", "cloudsen_168")
        self.assertEqual(len(x["series"]["S2"]["observations"]), 5)
        self.assertIn("CM1", x["selected_class_percent"])
        self.assertEqual(x["source_counts"], {"S2": 5})
        self.assertIsNone(x["series"]["S2"]["observations"][-1]["cloud_iou"])
        self.assertNotIn("selected_class_percent", profile("cloudsen", "cloudsen_168", limit=0))
        self.assertTrue(x["series"]["S2"]["summary"]["pooled_cloud_iou"] > 0)


if __name__ == "__main__":
    unittest.main()
