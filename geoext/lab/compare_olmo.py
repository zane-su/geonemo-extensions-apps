"""Replay a first-date island query against four later observations of the same scene."""

import numpy as np

from . import RESULTS, check, read, save, sha

EXAMPLE = RESULTS / "local-encoders/r6528_c9344_s128"
QUERY = (103, 87)
BUDGETS = (256, 512, 1024)


def search(features, valid, query, budget):
    """Return selected 10m pixels using cosine within a single feature space."""
    factor = 128 // features.shape[1]
    check(
        features.shape[1:3] == (128 // factor, 128 // factor)
        and valid.shape == features.shape[:-1]
        and budget % (factor**2) == 0,
        "Grid mismatch",
    )
    x, y = query
    check(valid[0, y // factor, x // factor], "First-date query is not observed")
    q = features[0, y // factor, x // factor].astype(np.float64)
    q /= np.linalg.norm(q)
    k = budget // factor**2
    result = []
    for i in range(1, 5):
        values = features[i].reshape(-1, features.shape[-1]).astype(np.float64)
        ok = valid[i].ravel()
        check(
            int(ok.sum()) >= k and np.linalg.norm(values[ok], axis=1).min() > 0,
            "Insufficient observations",
        )
        scores = np.full(len(ok), -np.inf)
        scores[ok] = (values[ok] @ q) / np.linalg.norm(values[ok], axis=1)
        indices = np.argsort(-scores, kind="stable")[:k]
        keep = np.zeros_like(valid[i])
        keep.flat[indices] = True
        result.append(keep.repeat(factor, axis=0).repeat(factor, axis=1))
    return np.stack(result)


def run():
    data = {}
    summaries = {}
    arrays = {}
    sam = read(RESULTS / "sam.json")
    check(sha(RESULTS / "sam.npz") == sam["sha256"], "Spectral reference changed")
    days = [r["day"] for r in sam["rows"]]
    with np.load(RESULTS / "sam.npz", allow_pickle=False) as f:
        refs = np.stack([f[d][0] for d in days])
    for label, name in [("nano40", "olmoearth"), ("base10", "olmoearth-v13")]:
        doc = read(EXAMPLE / (name + ".json"))
        path = EXAMPLE / (name + ".npz")
        check(
            doc["summary"]["sha256"] == sha(path) and doc["input"]["days"] == days,
            "Encoder mismatch",
        )
        with np.load(path, allow_pickle=False) as f:
            data[label] = (f["features"], f["valid"])
    base, ok = data["base10"]
    coarse = base.reshape(5, 32, 4, 32, 4, 128).mean(axis=(2, 4))
    shared = ok.reshape(5, 32, 4, 32, 4).all(axis=(2, 4))
    check(np.array_equal(shared, data["nano40"][1]), "Different observation masks")
    data["base40"] = (coarse, shared)
    for name, (features, valid) in data.items():
        summaries[name] = {}
        for budget in BUDGETS:
            kept = search(features, valid, QUERY, budget)
            overlaps = (kept & refs[1:]).sum(axis=(1, 2))
            iou = overlaps / (kept | refs[1:]).sum(axis=(1, 2))
            arrays[name + "_" + str(budget)] = kept
            summaries[name][str(budget)] = {
                "intersection": overlaps.tolist(),
                "iou": iou.tolist(),
                "mean": float(iou.mean()),
            }
    path = RESULTS / "olmoearth-replay.npz"
    np.savez_compressed(path, **arrays)
    result = {
        "dates": days,
        "query_xy": list(QUERY),
        "reference": "NIR/NDWI connected land component",
        "ground_truth": None,
        "budgets": BUDGETS,
        "sha256": sha(path),
        "results": summaries,
    }
    save(path.with_suffix(".json"), result)
    return result


if __name__ == "__main__":
    for name, row in run()["results"].items():
        print(name, {b: round(v["mean"], 5) for b, v in row.items()})
