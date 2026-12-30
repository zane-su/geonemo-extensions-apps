"""Small, fixed, independently verifiable samples. Never mix gallery, query and holdout."""

from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import rasterio
from PIL import Image

from . import BASE, DATA, RESULTS, check, read, save, sha


def verify(folder):
    meta = read(folder / "sources.json")
    for entry in meta["files"]:
        p = BASE / entry["path"]
        check(
            folder.resolve() in p.resolve().parents
            and p.stat().st_size == entry["bytes"]
            and sha(p) == entry["sha256"],
            f"Input mismatch: {p.name}",
        )
    return meta


def eurosat():
    folder = DATA / "eurosat100"
    verify(folder)
    records = []
    seen = set()
    with ZipFile(folder / "EuroSAT100.zip") as z:
        files = {Path(s).stem: s for s in z.namelist() if s.endswith(".tif")}
        check(len(files) == 100, "Expected 100 EuroSAT chips")
        for split, n in [("train", 60), ("val", 20), ("test", 20)]:
            ids = [
                Path(r).stem for r in (folder / f"eurosat-100-{split}.txt").read_text().splitlines()
            ]
            check(len(ids) == len(set(ids)) == n and not seen.intersection(ids), "Split leak")
            seen.update(ids)
            classes = Counter(r.rsplit("_", 1)[0] for r in ids)
            check(
                len(classes) == 10 and set(classes.values()) == {n // 10},
                "Unbalanced EuroSAT split",
            )
            for name in ids:
                check(name in files, "Image missing")
                with rasterio.MemoryFile(z.read(files[name])) as mem, mem.open() as src:
                    check(
                        src.shape == (64, 64) and src.count == 13 and src.crs is not None,
                        "EuroSAT schema",
                    )
                    image = None
                    if split != "test":
                        rgb = src.read([4, 3, 2]).transpose(1, 2, 0).astype("float32")
                        image = Image.fromarray(
                            np.rint(255 * np.clip(rgb / 3000, 0, 1)).astype(np.uint8)
                        )
                    records.append(
                        ({"name": name, "split": split, "label": name.rsplit("_", 1)[0]}, image)
                    )
    return records


def levir():
    folder = DATA / "levir"
    meta = verify(folder)
    annotations = [BASE / t["path"] for t in meta["files"] if t["path"].endswith(".txt")]
    data = []
    for file in annotations:
        group = file.stem.rsplit("_", 2)[0]
        check(group in meta["groups"], "Unexpected scene")
        with Image.open(file.with_suffix(".png")) as im:
            check(im.size == (512, 512) and im.mode == "RGB", "LEVIR pixel format")
            image = im.copy()
        boxes = []
        for line in file.read_text().splitlines():
            if not line.strip():
                continue
            cls, x, y, w, h = map(float, line.split())
            check(
                cls == 0
                and w > 0
                and h > 0
                and 0 <= x - w / 2 <= x + w / 2 <= 1
                and 0 <= y - h / 2 <= y + h / 2 <= 1,
                "Invalid YOLO box",
            )
            boxes.append([round(v * 512, 4) for v in (x - w / 2, y - h / 2, x + w / 2, y + h / 2)])
        data.append(
            (
                {"name": file.stem, "scene": group, "positive": bool(boxes), "boxes_xyxy": boxes},
                image,
            )
        )
    check(
        len(data) == 12
        and Counter((r["scene"], r["positive"]) for r, _ in data)
        == Counter((g, p) for g in meta["groups"] for p in (True, False)),
        "Expected six held-out scene pairs",
    )
    return data


def water_metrics(pred, truth, valid):
    check(pred.shape == truth.shape == valid.shape, "Grid mismatch")
    valid = valid & (truth != -1)
    positive = truth == 1
    tp = int((valid & pred & positive).sum())
    fp = int((valid & pred & ~positive).sum())
    fn = int((valid & ~pred & positive).sum())
    union = tp + fp + fn
    return {
        "evaluable_pixels": int(valid.sum()),
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "iou": tp / union if union else None,
        "status": "scored" if union else ("empty_union" if valid.any() else "no_valid_labels"),
    }


def flood(folder=None):
    folder = folder or DATA / "flood"
    src = verify(folder)
    allrows = []
    for name in src["ids"]:
        grids = []
        arrays = []
        for layer, n in [("S1Hand", 2), ("S2Hand", 13), ("LabelHand", 1)]:
            with rasterio.open(folder / f"{name}_{layer}.tif") as ds:
                check(
                    ds.crs.to_epsg() == 4326 and ds.shape == (512, 512) and ds.count == n,
                    "Invalid flood shape",
                )
                if n == 2:
                    check(ds.descriptions == ("VV", "VH"), "Polarization mismatch")
                if n == 13:
                    check(
                        ds.descriptions[1:4] == ("B2", "B3", "B4") and ds.descriptions[7] == "B8",
                        "Spectral mismatch",
                    )
                grids.append(ds.transform)
                arrays.append(ds.read())
        check(
            all(grids[0].almost_equals(g, precision=1e-11) for g in grids),
            "S1/S2/labels not aligned",
        )
        s1, s2, label = arrays
        truth = label[0]
        check(np.isin(truth, [-1, 0, 1]).all(), "Unexpected label")
        vv = s1[0]
        g, nir = s2[[2, 7]].astype("float32")
        valid = np.isfinite(vv) & (g > 0) & (nir > 0)
        allrows.append(
            {
                "name": name,
                "ignored": int((truth == -1).sum()),
                "water": int((truth == 1).sum()),
                "radar": water_metrics(vv < -17, truth, valid),
                "optical": water_metrics(g > nir, truth, valid),
            }
        )
    total = {}
    for modality in ("radar", "optical"):
        counts = {k: sum(row[modality][k] for row in allrows) for k in ("tp", "fp", "fn")}
        union = sum(counts.values())
        total[modality] = dict(**counts, micro_iou=counts["tp"] / union if union else None)
    return {
        "split": "validation",
        "rules": {"radar": "VV < -17 dB", "optical": "NDWI > 0"},
        "common_mask": "label >= 0, finite VV, B3 and B8 > 0. No cloud mask.",
        "rows": allrows,
        "total": total,
    }


def audit():
    eur = eurosat()
    boxes = levir()
    water = flood()
    gallery = Counter(r["split"] for r, _ in eur)
    lengths = [max(x2 - x1, y2 - y1) for r, _ in boxes for x1, y1, x2, y2 in r["boxes_xyxy"]]
    stats = {
        "eurosat": dict(gallery),
        "levir": {
            "images": len(boxes),
            "scenes": len({r["scene"] for r, _ in boxes}),
            "positives": sum(r["positive"] for r, _ in boxes),
            "boxes": len(lengths),
            "median_long_side_px": float(np.median(lengths)),
        },
        "flood": dict(
            triples=len(water["rows"]),
            scored=sum(r["radar"]["status"] == "scored" for r in water["rows"]),
            **water["total"],
        ),
    }
    save(
        RESULTS / "benchmark.json",
        {"summary": stats, "levir": [r for r, _ in boxes], "flood": water},
    )
    return stats


if __name__ == "__main__":
    print(audit())
