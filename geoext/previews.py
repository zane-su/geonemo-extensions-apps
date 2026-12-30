"""Expose only the RGB WebP cutouts in the current Sentinel-2 release."""

import hashlib
import json
import re
from functools import lru_cache

from .settings import BASE, DATA, UI, save

ROOT = DATA / "rgb"
ART = BASE / "artifacts"


@lru_cache(maxsize=1)
def inventory():
    entries = {}
    if not (ART / "raster.json").is_file():
        return entries
    for scene in json.loads((ART / "raster.json").read_text())["scenes"]:
        day, name = scene["day"], scene["product"]
        if not re.fullmatch(
            r"S2[BC]_MSIL2A_\d{8}T\d{6}_N\d{4}_R\d{3}_T11SLT_\d{8}T\d{6}\.SAFE", name
        ):
            raise ValueError("Unexpected product")
        if name.split("_")[2][:8] != day.replace("-", "") or not re.fullmatch(r"2026-10-\d\d", day):
            raise ValueError("Date/product mismatch")
        rows = json.loads((DATA / "chips" / (day + ".json")).read_text())["records"]
        for x in rows:
            row, col = x["chip_row"], x["chip_col"]
            if x["product_uri"] != name or any(
                type(n) is not int or not 0 <= n <= 10980 - 128 for n in (row, col)
            ):
                raise ValueError("Invalid coordinates")
            part = f"r{row}_c{col}_s128.webp"
            path = ROOT / name / part
            if path.resolve() != path:
                raise ValueError("Previews must be regular files")
            entries[(day, part)] = path
    if len(entries) != 910:
        raise ValueError("Incomplete preview mapping")
    return entries


def report_links():
    result = {}
    for key, f in (("ships", "tour.json"), ("cloud", "cloud-gkb.json")):
        path = ART / f
        if path.is_file():
            aid = json.loads(path.read_text())["id"]
            if re.fullmatch(r"gkb_[A-Z0-9]{26}", aid):
                result[key] = UI + "/gkb/" + aid
    return result


def verify():
    from PIL import Image

    index = inventory()
    if len(index) != 910:
        raise ValueError("Sentinel table not ready")
    items = {}
    for (day, name), p in index.items():
        with Image.open(p) as im:
            im.load()
            if im.format != "WEBP" or im.size != (128, 128) or im.mode != "RGB":
                raise ValueError(f"Invalid WebP: {p}")
        items[f"{day}/{name}"] = hashlib.sha256(p.read_bytes()).hexdigest()
    path = ART / "preview-sha256.json"
    if path.exists():
        if json.loads(path.read_text()) != items:
            raise RuntimeError("Preview digest mismatch")
    else:
        save(path, items)
    print(len(items), "RGB WebPs, all decoded and verified")


if __name__ == "__main__":
    verify()
