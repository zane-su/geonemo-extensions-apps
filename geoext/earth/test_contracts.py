"""No inference or server required. Use the shared MCP environment for schema tests."""

import unittest
from unittest.mock import patch

from pydantic import ValidationError

from geoext.earth import DAYS, artifact, run_dir, sites
from geoext.earth.contracts import SCHEMAS, resolve

SAM = "ep_" + "a" * 32
DINO = "ep_" + "b" * 32
SITE = "r6528_c9344"
OTHER = "r6400_c9216"


def parent(uid):
    return {
        "kind": "sam" if uid == SAM else "dinov3",
        "status": "succeeded",
        "earth": {"site": SITE, "frames": [{"date": DAYS[0], "pixels": 10, "site": OTHER}]},
    }


class Contracts(unittest.TestCase):
    def test_inventory(self):
        self.assertEqual(len(sites()), 182)
        self.assertEqual(sum(map(len, sites().values())), 910)

    def test_exclude_paths(self):
        for model, cls in SCHEMAS.items():
            with self.subTest(model=model), self.assertRaises(ValidationError):
                cls.model_validate({"target": "../file", "date": DAYS[0], "prompt": "island_box"})
        with self.assertRaises(ValueError):
            run_dir("../etc")
        with self.assertRaises(ValueError):
            artifact(parent(SAM), "worker.log")

    def test_date_scope(self):
        for dates in [[], ["2026-10-08"], [DAYS[0], DAYS[0]]]:
            with self.assertRaises(ValidationError):
                SCHEMAS["sam"](target=SITE, prompt="island_box", dates=dates)
        with self.assertRaises(ValidationError):
            SCHEMAS["tessera"](target=SITE, mode="joint")
        with self.assertRaises(ValidationError):
            SCHEMAS["dinov3"](target=SITE, date=DAYS[0], k=13)

    def test_pixels(self):
        for invalid in ("0,2,129,127", "30,1,30,1", "-1,0,4,4", "island"):
            with self.assertRaises(ValueError):
                resolve("sam", {"target": SITE, "prompt": invalid})
        self.assertEqual(resolve("sam3", {"target": SITE, "prompt": "island"})["text"], "island")
        self.assertEqual(len(resolve("sam", {"target": SITE, "prompt": "island_box"})["boxes"]), 5)

    @patch("geoext.earth.contracts.task", parent)
    def test_lineage(self):
        resolved = resolve("tessera", {"target": SAM, "region": SAM})
        self.assertEqual(resolved["parents"], [SAM])
        self.assertEqual(resolved["site"], SITE)
        self.assertEqual(
            resolve("sam3", {"target": DINO + ":1", "prompt": "island"})["site"], OTHER
        )
        with self.assertRaises(ValueError):
            resolve("sam3", {"target": DINO + ":2", "prompt": "island"})
        with self.assertRaises(ValueError):
            resolve("olmoearth", {"target": DINO + ":1", "region": SAM})
        with self.assertRaises(ValueError):
            resolve("tessera", {"target": SITE, "region": DINO})
        with self.assertRaises(ValueError):
            resolve("sam", {"target": SITE, "prompt": SAM, "dates": [DAYS[2]]})


if __name__ == "__main__":
    unittest.main()
