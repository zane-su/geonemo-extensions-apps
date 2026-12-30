"""Read a co-registered Sentinel-2 chip from the existing SAFE products on CPU."""

import datetime as dt
import os
from time import monotonic

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.windows import Window

from geoext.scene import records
from geoext.settings import PLATFORM as HOME

from . import DATA, check, read, save, sha
from .harbor import key

NATIVE = {
    "B02": 10,
    "B03": 10,
    "B04": 10,
    "B08": 10,
    "B05": 20,
    "B06": 20,
    "B07": 20,
    "B8A": 20,
    "B11": 20,
    "B12": 20,
    "B01": 60,
    "B09": 60,
    "SCL": 20,
}
DATES = tuple(f"2026-10-{d:02}" for d in [4, 9, 14, 19, 24])


def load(y, x):
    folder = DATA / "sentinel2" / f"r{y}_c{x}_s128"
    archive = folder / "original.npz"
    receipt = folder / "inputs.json"
    if not receipt.is_file():
        stage(y, x, archive, receipt)
    doc = read(receipt)
    check(
        doc["row"] == y
        and doc["column"] == x
        and doc["days"] == list(DATES)
        and doc["sha256"] == sha(archive)
        and doc["bands"] == list(NATIVE),
        "Invalid Sentinel input",
    )
    with np.load(archive, allow_pickle=False) as arrays:
        values = arrays["data"]
    check(values.shape == (5, 128, 128, len(NATIVE)) and values.dtype == np.uint16, "Bad cube")
    return doc, values


def stage(y, x, archive, receipt):
    start = monotonic()
    selection = [r for r in records() if key(r)[1:] == (y, x)]
    check([key(r)[0] for r in selection] == list(DATES), "Choose a chip in all 5 Long Beach passes")
    grid = None
    stack = []
    sources = []
    for item in selection:
        product = item["product_uri"]
        root = HOME / "maritime/products" / product / "GRANULE"
        check(
            root.is_dir() and root.parent.parent == HOME / "maritime/products",
            "Local SAFE unavailable",
        )
        bands = []
        for name, res in NATIVE.items():
            (path,) = root.glob(f"*/IMG_DATA/R{res}m/*_{name}_{res}m.jp2")
            with rasterio.open(path) as src:
                t = src.transform
                check(
                    src.crs.to_epsg() == 32611 and t.a == -t.e == res and t.b == t.d == 0,
                    "Unexpected grid",
                )
                if grid is None:
                    grid = [t.c, t.f]
                check(grid == [t.c, t.f], "Unaligned product grid")
                win = Window(x * 10 / res, y * 10 / res, 1280 / res, 1280 / res)
                arr = src.read(
                    1,
                    window=win,
                    out_shape=(128, 128),
                    resampling=Resampling.nearest if name == "SCL" else Resampling.bilinear,
                )
            bands.append(arr.astype(np.uint16))
        stack.append(np.stack(bands, axis=-1))
        sources.append(product)
        print(key(item)[0], "SAFE", round(monotonic() - start, 2), flush=True)
    archive.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(archive, data=np.stack(stack))
    save(
        receipt,
        {
            "bands": list(NATIVE),
            "days": list(DATES),
            "row": y,
            "column": x,
            "products": sources,
            "crs": "EPSG:32611",
            "upper_left": [grid[0] + 10 * x, grid[1] - 10 * y],
            "pixel_size": [10, -10],
            "values": "raw SAFE L2A DN, bilinear; SCL nearest",
            "sha256": sha(archive),
        },
    )


def inputs(row, column, bands):
    doc, values = load(row, column)
    x = values[..., [doc["bands"].index(b) for b in bands]]
    valid = (x > 0).all(axis=-1) & np.isin(values[..., -1], [4, 5, 6])
    dates = [dt.date.fromisoformat(d) for d in doc["days"]]
    check(valid.any() and np.isfinite(x).all(), "No valid observations")
    return doc, x, valid, dates


if __name__ == "__main__":
    os.umask(0o077)
    with rasterio.Env(GDAL_NUM_THREADS="2", OPJ_NUM_THREADS="2"):
        print(inputs(6528, 9344, list(NATIVE)[:-1])[2].sum(axis=(1, 2)))
