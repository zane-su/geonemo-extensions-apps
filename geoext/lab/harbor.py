"""How many prior high-score Maritime candidate centers survive a retrieval budget?"""

import os
from time import monotonic

import numpy as np
from PIL import Image

from geoext.scene import name_at, records

from . import RESULTS, ROOT, check, read, save, sha

HOME = ROOT / "local/geo"
MODEL_ID = "dinov3-sat493m-longbeach"
ANCHOR = ("2026-10-04", 7296, 9472)


def key(row):
    return row["sensing_time"][:10], row["chip_row"], row["chip_col"]


def encode(items):
    import torch

    from . import WEIGHTS
    from .bench import verify
    from .retrieval import load

    start = monotonic()
    RESULTS.mkdir(exist_ok=True, parents=True)
    out = RESULTS / (MODEL_ID + ".npy")
    receipt = out.with_suffix(".json")
    manifest = HOME / "artifacts/preview-sha256.json"
    hashes = read(manifest)
    ids = [r["chip_id"] for r in items]
    if receipt.exists():
        doc = read(receipt)
        check(
            doc["sha256"] == sha(out) and doc["rows"] == ids and sha(manifest) == doc["manifest"],
            "Existing harbor vectors do not match inputs",
        )
        check(
            doc["model"]["revision"] == verify(WEIGHTS / "dinov3")["revision"], "DINO model changed"
        )
        return np.load(out, allow_pickle=False)
    model, transform, dimension, provenance = load("dinov3")
    parts = []
    with torch.inference_mode():
        for i in range(0, len(items), 4):
            batch = []
            for r in items[i : i + 4]:
                date, y, x = key(r)
                name = name_at(y, x)
                path = HOME / "data/rgb" / r["product_uri"] / name
                check(sha(path) == hashes[date + "/" + name], "Preview mismatch")
                with Image.open(path) as im:
                    batch.append(transform(im))
            vectors = model(torch.stack(batch))
            parts.append(torch.nn.functional.normalize(vectors.float(), dim=1).numpy())
            if i % 120 == 0:
                print(i + len(batch), len(items), round(monotonic() - start, 2), "s", flush=True)
    values = np.concatenate(parts)
    check(values.shape == (910, dimension) and np.isfinite(values).all(), "Wrong DINO matrix")
    np.save(out, values, allow_pickle=False)
    save(
        receipt,
        {
            "sha256": sha(out),
            "rows": ids,
            "model": provenance,
            "seconds": monotonic() - start,
            "manifest": sha(manifest),
        },
    )
    return values


if __name__ == "__main__":
    os.umask(0o077)
    entries = records()
    print("shape", encode(entries).shape, flush=True)
