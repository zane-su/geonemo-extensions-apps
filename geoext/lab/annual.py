"""Pin a tiny geographic window of the annual products, then replay offline on CPU."""

import math
import os
import sys
import tempfile
from pathlib import Path

from . import BASE, DATA, RESULTS, check, read, save, sha

sys.path.insert(0, str(BASE / "zarr-runtime"))
import numpy as np
from pyproj import Transformer

STORES = {
    "olmoearth": "olmoearth/olmoearth-v1-3-embeddings/embeddings.zarr",
    "tessera": "tessera/tessera/zarr/v1.1-dclimate",
}
# Public Bahawalpur example, not an independent PV label.
SITE = (71.8430, 29.3094)
YEARS = (2024, 2025)


def dequantize(model, q, scale=None):
    check(q.dtype == np.int8 and q.ndim == 3 and q.shape[0] == 128, "Expected 128 int8 channels")
    raw = q.astype("float32")
    if model == "olmoearth":
        raw[q == -128] = np.nan
        return np.sign(raw) * (np.abs(raw) / 127.5) ** 2
    check(
        model == "tessera" and scale is not None and scale.shape == q.shape[1:],
        "Missing pixel scales",
    )
    scale = np.where(np.isfinite(scale) & (scale > 0), scale, np.nan).astype("float32")
    return raw * scale[None, ...]


def stage(model, lon, lat, years, dest):
    """Explicit network step. Only public metadata and relevant Zarr chunks are requested."""
    check(os.environ.get("CPU_OFFLINE") != "1", "Disable offline mode to download annual inputs")
    import zarr
    from obstore.store import S3Store

    check(-180 <= lon < 180 and -80 <= lat < 84, "Unsupported coordinates")
    endpoint = "https://data.source.coop"
    cfg = STORES[model]
    zarr.config.set({"array.sharding_coalesce_max_gap_bytes": 0, "async.concurrency": 3})
    s3 = S3Store.from_url(
        "s3://" + cfg,
        endpoint=endpoint,
        skip_signature=True,
        client_options={"timeout": "50s", "connect_timeout": "10s"},
        retry_config={"max_retries": 2},
    )
    store = zarr.storage.ObjectStore(s3, read_only=True)
    zone_id = f"utm{int((lon + 180) // 6) + 1:02d}"
    zone = zarr.open_group(store, path=zone_id, mode="r", zarr_format=3)
    meta = zone.attrs.asdict()
    crs = meta["proj:code"]
    a, b, c, d, e, f = meta["spatial:transform"]
    check(a == 10 and e == -10 and b == d == 0, "Unsupported grid")
    x, y = Transformer.from_crs(4326, crs, always_xy=True).transform(lon, lat)
    row, col = math.floor((y - f) / e), math.floor((x - c) / a)
    data = zone["embeddings"]
    available = [int(t) for t in zone["time"][:]]
    print(model, crs, row, col, available, data.shape, flush=True)
    radius = 2
    check(
        all(y in available for y in years) and len(available) == data.shape[0], "Year unavailable"
    )
    check(
        radius <= row < data.shape[2] - radius and radius <= col < data.shape[3] - radius,
        "Outside grid",
    )
    sy, sx = slice(row - radius, row + radius + 1), slice(col - radius, col + radius + 1)
    record = {
        "product": model,
        "store": endpoint + "/" + cfg,
        "zone": zone_id,
        "crs": crs,
        "point_lon_lat": [lon, lat],
        "grid_origin": [c, f],
        "pixel_size": [a, e],
        "row": row,
        "col": col,
        "pixel_center": [c + (col + 0.5) * a, f + (row + 0.5) * e],
        "radius_px": radius,
        "available": available,
        "files": [],
    }
    dest.mkdir(exist_ok=True, parents=True)
    for year in years:
        t = available.index(year)
        file = dest / f"{year}.npz"
        if not file.exists():
            raw = {"q": data[t, :, sy, sx]}
            if model == "tessera":
                raw["scale"] = zone["scales"][t, sy, sx]
            arr = dequantize(model, **raw)
            check(np.isfinite(arr[:, radius, radius]).all(), f"Missing {model} center for {year}")
            with tempfile.NamedTemporaryFile(dir=dest, delete=False) as tmp:
                np.savez_compressed(tmp, **raw)
            Path(tmp.name).replace(file)
        record["files"].append({"year": year, "name": file.name, "sha256": sha(file)})
        print(year, file.name, file.stat().st_size, flush=True)
    save(dest / "sample.json", record)


def run(model, sample=None):
    folder = DATA / model if sample is None else Path(sample)
    meta = read(folder / "sample.json")
    check(
        meta["product"] == model and meta["store"] == "https://data.source.coop/" + STORES[model],
        "Product mismatch",
    )
    years = [item["year"] for item in meta["files"]]
    check(
        len(years) == 2
        and all(type(y) is int and y in meta["available"] for y in years)
        and years[0] < years[1],
        "Invalid years",
    )
    if sample is None:
        check(tuple(meta["point_lon_lat"]) == SITE and years == list(YEARS), "Wrong site/year")
    lon, lat = meta["point_lon_lat"]
    left, top = meta["grid_origin"]
    x, y = Transformer.from_crs(4326, meta["crs"], always_xy=True).transform(lon, lat)
    row, col = math.floor((top - y) / 10), math.floor((x - left) / 10)
    check(
        meta["radius_px"] == 2
        and meta["pixel_size"] == [10, -10]
        and (row, col) == (meta["row"], meta["col"])
        and meta["pixel_center"] == [left + 10 * col + 5, top - 10 * row - 5],
        "Source grid mismatch",
    )
    windows = []
    shared = np.ones((5, 5), dtype=bool)
    for item in meta["files"]:
        path = folder / (str(item["year"]) + ".npz")
        check(item["name"] == path.name and sha(path) == item["sha256"], "Source hash mismatch")
        with np.load(path, allow_pickle=False) as raw:
            values = dequantize(model, **raw)
        check(values.shape == (128, 5, 5), "Window size mismatch")
        valid = np.isfinite(values).all(axis=0) & (np.linalg.norm(values, axis=0) > 0)
        check(valid[2, 2], "No center pixel")
        shared &= valid
        windows.append(values)
        item.update(valid_pixels=int(valid.sum()))
    vectors = []
    for item, values in zip(meta["files"], windows, strict=True):
        v = values[:, shared].mean(axis=1, dtype="float64")
        check(np.linalg.norm(v) > 0, "Zero vector")
        vectors.append(v / np.linalg.norm(v))
        item.update(mean_norm=float(np.linalg.norm(v)))
    destination = RESULTS if sample is None else RESULTS / "custom" / sha(folder / "sample.json")
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / f"{model}.npy"
    np.save(output, np.array(vectors, dtype="float32"), allow_pickle=False)
    meta.update(
        mode="precomputed-window-mean-l2",
        dimensions=128,
        common_pixels=int(shared.sum()),
        cosine=float(vectors[0] @ vectors[1]),
        result_sha256=sha(output),
    )
    save(destination / (model + ".json"), meta)
    return {
        "pack": model,
        "years": years,
        "output": str(output),
        "pixels": [r["valid_pixels"] for r in meta["files"]],
        "dim": 128,
        "cosine": round(meta["cosine"], 5),
        "source": "precomputed",
    }


def main():
    import argparse

    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="+", choices=STORES)
    parser.add_argument("--point", type=float, nargs=2, default=SITE, metavar=("LON", "LAT"))
    parser.add_argument("--years", type=int, nargs=2, default=YEARS)
    options = parser.parse_args()
    point, years = tuple(options.point), tuple(options.years)
    check(years[0] < years[1], "Years should be increasing")
    for name in options.models:
        dest = DATA / name
        if (point, years) != (SITE, YEARS):
            dest = DATA / "custom" / name / ("_".join(map(str, (*point, *years))))
        if not (dest / "sample.json").is_file():
            stage(name, *point, years, dest)
        print(run(name, dest if dest != DATA / name else None), flush=True)


if __name__ == "__main__":
    main()
