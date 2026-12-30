"""Compute supporting evidence from the published SAFE windows. No manual site list."""

import os
from collections import defaultdict
from pathlib import Path

import numpy as np
import rasterio.features as rf
from affine import Affine
from shapely import make_valid
from shapely.geometry import shape

from ..settings import BASE, DATA, save
from . import ART, name_at, read, records, sha

SIZE = 128


def evidence(rasters, mask, water):
    """Look for isolated compact structures across seams, excluding moving boats.

    The output is evidence of shape and persistence only. Single-pixel bridges,
    small vessels, sandbars or piers can affect these measurements.
    """
    features = defaultdict(list)
    height, width = mask.shape
    for geom, _ in rf.shapes(mask.astype("uint8"), mask=mask, connectivity=8):
        obj = make_valid(shape(geom))
        left, top, right, bottom = [int(x) for x in obj.bounds]
        w, h = right - left, bottom - top
        if (
            obj.area < 80
            or obj.area > 16000
            or min(w, h) < 9
            or max(w, h) > 3.2 * min(w, h)
            or obj.area < 0.28 * w * h
            or min(left, top, width - right, height - bottom) < 8
        ):
            continue
        x, y = left - 8, top - 8
        land = rf.rasterize(
            [(obj, 1)], out_shape=(h + 16, w + 16), transform=Affine.translation(x, y)
        ).astype(bool)
        ring = rf.rasterize(
            [(obj.buffer(7).difference(obj.buffer(2)), 1)],
            out_shape=land.shape,
            transform=Affine.translation(x, y),
        ).astype(bool)
        window = np.s_[:, y : bottom + 8, x : right + 8]
        # Require both repeat visibility and water on all sides, not merely a bright center.
        overlaps = rasters[window][:, land].mean(axis=1)
        moat = water[window][:, ring].mean(axis=1)
        visible = (overlaps >= 0.68) & (moat >= 0.77)
        if visible.sum() < 4:
            continue
        gy, gx = np.nonzero(land)
        ids = (gy + y) // SIZE * (width // SIZE) + (gx + x) // SIZE
        q = int(np.argmax(np.bincount(ids)))
        rr, cc = divmod(q, width // SIZE)
        frac = float((ids == q).mean())
        box = [
            max(0, left - cc * SIZE),
            max(0, top - rr * SIZE),
            min(SIZE, right - cc * SIZE),
            min(SIZE, bottom - rr * SIZE),
        ]
        for t in np.flatnonzero(visible):
            features[int(t), rr, cc].append(
                dict(
                    box=box,
                    support=int(visible.sum()),
                    pixels=int(land.sum()),
                    visible_share=round(frac, 3),
                    ring_water=round(float(moat[t]), 3),
                    cross_border=frac < 1,
                )
            )
    return features


def build():
    ART.mkdir(parents=True, exist_ok=True)
    os.umask(0o077)
    items = records()
    docs = read(BASE / "artifacts/raster.json")["scenes"]
    rows, cols = (sorted({r[f"chip_{axis}"] for r in items}) for axis in ("row", "col"))
    height, width = len(rows) * SIZE, len(cols) * SIZE
    days = [r["day"] for r in docs]
    land, wet, result = [], [], {}
    for scene in docs:
        day = scene["day"]
        path = DATA / "chips" / (day + ".npy")
        if sha(path) != scene["sha256"]:
            raise ValueError("Invalid SAFE cache")
        values = np.load(path, mmap_mode="r", allow_pickle=False)
        ordered = [r for r in items if r["sensing_time"][:10] == day]
        if [(r["chip_row"], r["chip_col"]) for r in ordered] != [
            (i, j) for i in rows for j in cols
        ] or values.shape != (len(ordered), SIZE, SIZE, len(scene["bands"])):
            raise ValueError("Inconsistent chip grid")

        def band(code):
            a = values[:, :, :, scene["bands"].index(code)]
            return (
                a.reshape(len(rows), len(cols), SIZE, SIZE)
                .transpose(0, 2, 1, 3)
                .reshape(height, width)
            )

        # Values were already offset-corrected to 10,000 * reflectance by geo.sentinel.
        green, red, nir = band("B03"), band("B04"), band("B08")
        valid = (green > 0) & (nir > 0)
        ndwi = (green - nir) / np.maximum(green + nir, 1)
        ndvi = (nir - red) / np.maximum(nir + red, 1)
        firm = valid & (nir > 430) & (ndwi < 0.08)
        water = valid & (nir < 430) & ((ndwi > 0.08) | (nir < 90))
        land.append(firm)
        wet.append(water)
        veg = firm & (ndvi > 0.32)
        for i, r in enumerate(ordered):
            a, b = divmod(i, len(cols))
            area = np.s_[a * SIZE : (a + 1) * SIZE, b * SIZE : (b + 1) * SIZE]
            m = firm[area]
            edges = int((m[1:] != m[:-1]).sum() + (m[:, 1:] != m[:, :-1]).sum())
            result[f"{day}/{name_at(r['chip_row'], r['chip_col'])}"] = dict(
                water=round(float(water[area].mean()), 4),
                land=round(float(m.mean()), 4),
                vegetation=round(float(veg[area].mean()), 4),
                valid=round(float(valid[area].mean()), 4),
                edges=edges,
                isolated=[],
            )
    stacks = np.stack(land)
    stable = stacks.sum(axis=0) >= 4
    for (t, a, b), found in evidence(stacks, stable, np.stack(wet)).items():
        result[f"{days[t]}/{name_at(rows[a], cols[b])}"]["isolated"] = found
    save(
        ART / "evidence.json",
        dict(
            days=days,
            rows=rows,
            cols=cols,
            scenes=result,
            raster_sha256=sha(BASE / "artifacts/raster.json"),
            sources={s["day"]: s["sha256"] for s in docs},
            algorithm_sha256=sha(Path(__file__)),
        ),
    )
    print(
        len(result),
        "multispectral tile checks",
        sum(bool(x["isolated"]) for x in result.values()),
        "views with persistent compact features",
    )


if __name__ == "__main__":
    build()
