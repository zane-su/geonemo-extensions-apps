"""A shared, verified set of RGB crops, prompts and spectral reference masks."""

import numpy as np
from PIL import Image

from . import ROOT, check, read, sha


def component(land, box):
    """Select the eight-connected land component containing the prompt center."""
    y, x = (box[1] + box[3]) // 2, (box[0] + box[2]) // 2
    check(land[y, x], "Center is outside the reference land mask")
    rule = np.zeros_like(land)
    rule[y, x] = True
    pending = [(y, x)]
    while pending:
        y, x = pending.pop()
        for u in range(max(y - 1, 0), min(y + 2, land.shape[0])):
            for v in range(max(x - 1, 0), min(x + 2, land.shape[1])):
                if land[u, v] and not rule[u, v]:
                    rule[u, v] = True
                    pending.append((u, v))
    return rule


def island_chips():
    root = ROOT / "local/geo"
    evidence = read(root / "artifacts/scene-search/evidence.json")
    previews = read(root / "artifacts/preview-sha256.json")
    row, col = 6528, 9344
    for day in evidence["days"]:
        stem = f"r{row}_c{col}_s128.webp"
        key = day + "/" + stem
        (proposal,) = evidence["scenes"][key]["isolated"]
        check(proposal["support"] >= 4 and not proposal["cross_border"], "Unsupported proposal")
        doc = read(root / "data/chips" / (day + ".json"))
        (idx,) = [
            i for i, r in enumerate(doc["records"]) if r["chip_row"] == row and r["chip_col"] == col
        ]
        entry = doc["records"][idx]
        path = root / "data/rgb" / entry["product_uri"] / stem
        stack = root / "data/chips" / (day + ".npy")
        check(
            sha(path) == previews[key] and sha(stack) == doc["report"]["sha256"],
            "Invalid scene inputs",
        )
        values = np.load(stack, mmap_mode="r", allow_pickle=False)[idx]
        green, nir = [values[:, :, doc["report"]["bands"].index(b)] for b in ("B03", "B08")]
        ndwi = (green - nir) / np.maximum(green + nir, 1)
        valid = (green > 0) & (nir > 0)
        land = valid & (nir > 430) & (ndwi < 0.08)
        box = proposal["box"]
        rule = component(land, box)
        with Image.open(path) as im:
            yield day, entry["product_uri"], im.convert("RGB"), box, rule, valid
