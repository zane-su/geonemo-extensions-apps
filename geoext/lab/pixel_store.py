"""Local offline validation of a typed Zarr pixel cache. Source jobs remain immutable.

Use appctl.py pixels. No model or network required.
"""

import argparse
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np

from geoext.earth import DAYS, RUNS, artifact, sites, task
from geoext.lab import BASE, DATA, ROOT, check, read, save

sys.path.insert(0, str(BASE / "zarr-runtime"))
import zarr  # noqa: E402

CACHE = BASE / "pixel-pilot"
OUT = ROOT / "output/geo-multisensor"


def key(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def norm(x):
    return x / np.maximum(np.linalg.norm(x, axis=-1, keepdims=True), 1e-12)


def summary(x, valid):
    n = len(x)
    sums = np.where(valid[..., None], x, 0).reshape(n, 4, 32, 4, 32, 128).sum(axis=(2, 4))
    return norm(sums)


def layout(job):
    e = job["earth"]
    grid = read(DATA / "sentinel2" / (e["site"] + "_s128") / "inputs.json")
    check(
        grid["crs"] == "EPSG:32611"
        and grid["pixel_size"] == [10, -10]
        and grid["sha256"] == e["source_sha256"]
        and grid["days"] == list(DAYS) == e["days"],
        "unexpected grid",
    )
    group = "per_date" if len(e["shape"]) == 4 else "joint"
    schema = dict(
        pack=job["kind"],
        revision=e["revision"],
        mode=group,
        bands=e["bands"],
        preprocessing="local-s2-v1-positive-SCL456",
        dimension=128,
        step_m=10,
        field=e["details"].get("field", "tessera.encode_tile"),
        metric="cosine",
    )
    coords = dict(
        site=e["site"],
        crs=grid["crs"],
        upper_left=grid["upper_left"],
        pixel_size=grid["pixel_size"],
        dates=e["days"],
        source=grid["sha256"],
        chip_ids=[sites()[e["site"]][v]["chip_id"] for v in e["days"]],
    )
    return schema, coords


def add(db, job):
    e = job["earth"]
    schema, coords = layout(job)
    space = key(schema)
    cid = key([schema, coords])
    with np.load(artifact(job, "data.npz"), allow_pickle=False) as raw:
        x, ok = raw["features"], raw["valid"]
    if x.ndim == 3:
        x, ok = x[None], ok[None]
    n = 5 if schema["mode"] == "per_date" else 1
    check(
        x.shape == (n, 128, 128, 128)
        and ok.shape == x.shape[:-1]
        and x.dtype == np.float32
        and ok.dtype == bool
        and np.isfinite(x[ok]).all()
        and (np.linalg.norm(x[ok], axis=-1) > 0).all(),
        "invalid input",
    )
    digest = hashlib.sha256(x.tobytes() + ok.tobytes()).hexdigest()
    path = CACHE / (cid + ".zarr")
    check(path.resolve() == path, "Unexpected pixel cache link")
    match = db.execute("SELECT digest FROM cube WHERE cid=?", (cid,)).fetchone()
    if match:
        check(match[0] == digest, "same version produced different features")
    else:
        pooled = summary(x, ok)
        if not path.exists():
            with TemporaryDirectory(dir=CACHE) as tmp:
                p = Path(tmp) / "stage.zarr"
                store = zarr.open_group(str(p), mode="w", zarr_format=3)
                store.attrs.update(dict(schema=schema, coords=coords, digest=digest))
                for name, data, chunks in [
                    ("features", x, (1, 64, 64, 128)),
                    ("valid", ok, (1, 128, 128)),
                    ("pooled", pooled, (1, 4, 4, 128)),
                ]:
                    store.create_array(name, data=np.ascontiguousarray(data), chunks=chunks)
                p.rename(path)
        store = zarr.open_group(str(path), mode="r")
        check(
            store.attrs["digest"] == digest
            and store.attrs["schema"] == schema
            and store.attrs["coords"] == coords,
            "bad cube metadata",
        )
        for name, a in [("features", x), ("valid", ok), ("pooled", pooled)]:
            np.testing.assert_array_equal(a, store[name][:])
        west, north = coords["upper_left"]
        db.execute(
            "INSERT INTO cube VALUES (?,?,?,?,?,?)",
            (cid, space, coords["site"], west, north, digest),
        )
        for t in range(n):
            a, b = (DAYS[t], DAYS[t]) if n > 1 else (DAYS[0], DAYS[-1])
            rid = db.execute(
                "INSERT INTO layer(cid,slot,first,last) VALUES (?,?,?,?)",
                (cid, t, a, b),
            ).lastrowid
            db.execute(
                "INSERT INTO footprint VALUES (?,?,?,?,?)",
                (rid, west, west + 1280, north - 1280, north),
            )
    db.execute(
        "INSERT INTO provenance VALUES (?,?,?)",
        (job["id"], cid, e["files"]["data.npz"]),
    )
    return cid


def point(db, space, first, last, x, y):
    # R-tree is an approximate spatial filter. Recheck half-open boundaries on the actual grid.
    rows = db.execute(
        """SELECT c.cid,l.slot,c.west,c.north FROM footprint f
        JOIN layer l ON l.id=f.id JOIN cube c USING(cid)
        WHERE f.x0<=? AND f.x1>=? AND f.y0<=? AND f.y1>=?
        AND c.space=? AND l.first=? AND l.last=?""",
        (x, x, y, y, space, first, last),
    )
    for cid, t, w, n in rows:
        col, row = int((x - w) // 10), int((n - y) // 10)
        if 0 <= row < 128 and 0 <= col < 128:
            z = zarr.open_group(str(CACHE / (cid + ".zarr")), mode="r")
            if z["valid"][t, row, col]:
                yield cid, z["features"][t, row, col, :]


def trial(db, uid):
    job = task(uid)
    schema, coords = layout(job)
    space = key(schema)
    cid = key([schema, coords])
    cube = zarr.open_group(str(CACHE / (cid + ".zarr")), mode="r")
    x = cube["features"][0]
    ok = cube["valid"][0]
    with np.load(artifact(job, "data.npz"), allow_pickle=False) as src:
        region = src["region"][0] & ok
        check(region.any(), "No valid reference pixels")
        ref = norm(x[region].mean(axis=0))
        np.testing.assert_allclose(ref, src["reference"], atol=2e-6)
        replay = src["similarity"]
        error = max(
            float(np.max(np.abs(norm(cube["features"][j][m]) @ ref - replay[j][m])))
            for j, m in enumerate(cube["valid"][:])
            if m.any()
        )
        check(error < 2e-6, "SAM region replay mismatch")
    w, n = coords["upper_left"]
    r, c = map(int, np.argwhere(region)[0])
    u, v = w + 10 * c + 5, n - 10 * r - 5
    first, last = DAYS[0], DAYS[0] if schema["mode"] == "per_date" else DAYS[-1]
    hits = list(point(db, space, first, last, u, v))
    check(len(hits) == 1 and hits[0][0] == cid, "spatial join")
    np.testing.assert_array_equal(hits[0][1], x[r, c])
    check(not list(point(db, space, "1990-01-01", "1990-01-01", u, v)), "time leakage")
    # A second, caller-defined ROI on the same already encoded grid.
    box = x[32:80, 32:80][ok[32:80, 32:80]]
    check(len(box) > 0, "empty box")
    other_ref = norm(box.mean(axis=0))
    candidates = []
    for candidate, t, site in db.execute(
        """SELECT cid,slot,site FROM layer JOIN cube USING(cid)
        WHERE space=? AND first=? AND last=? AND site<>? ORDER BY cid""",
        (space, first, last, coords["site"]),
    ):
        z = zarr.open_group(str(CACHE / (candidate + ".zarr")), mode="r")
        mask = z["valid"][t]
        values = z["features"][t][mask]
        score = norm(values) @ ref
        f16 = norm(values.astype("float16").astype("float32")) @ ref
        rr, cc = np.nonzero(mask)
        blocks = (rr // 32) * 4 + cc // 32
        means = z["pooled"][t].reshape(16, -1)
        pooled = np.where(np.linalg.norm(means, axis=1) > 0, means @ ref, -np.inf)
        candidates.append((site, rr, cc, score, f16, blocks, pooled))
    check(
        sum(len(row[3]) for row in candidates) >= 10,
        "Need ten valid pixels from another compatible site",
    )
    ranks = np.concatenate([b[3] for b in candidates])
    quant = np.concatenate([b[4] for b in candidates])
    pooled = np.concatenate([b[6] for b in candidates])
    block = np.concatenate([b[5] + i * 16 for i, b in enumerate(candidates)])
    top = np.argsort(-ranks, kind="stable")[:10]
    selected = np.isin(block, np.argsort(-pooled, kind="stable")[:4])
    coarse = np.argsort(-np.where(selected, ranks, -np.inf), kind="stable")[:10]
    precision = np.argsort(-quant, kind="stable")[:10]
    coverage = {}
    # A coarse upper bound for this query, independently ranked 32 x 32 means.
    order = np.argsort(-pooled, kind="stable")
    for m in (1, 2, 4, 8, 16, 32):
        if m <= len(order):
            mask = np.isin(block, order[:m])
            coverage[m] = dict(pixels=int(mask.sum()), recall_at_10=float(mask[top].mean()))
    nearest = []
    for i in top:
        for site, rr, cc, s, *_ in candidates:
            if i < len(rr):
                nearest.append(dict(site=site, row=int(rr[i]), col=int(cc[i]), score=float(s[i])))
                break
            i -= len(rr)
    return dict(
        source_job=uid,
        space=schema,
        space_id=space,
        site=coords["site"],
        dates=[first, last],
        projected_center_m=[u, v],
        row=r,
        col=c,
        reference_pixels=int(region.sum()),
        replay_max_abs=error,
        second_roi_pixels=len(box),
        roi_reference_cosine=float(ref @ other_ref),
        other_sites=len(candidates),
        candidates=len(ranks),
        exact_top10=nearest,
        pooling_sweep=coverage,
        top4_block_pixels=int(selected.sum()),
        top4_block_recall_at_10=len(set(top) & set(coarse)) / 10,
        fp16_gallery_recall_at_10=len(set(top) & set(precision)) / 10,
        fp16_gallery_max_error=float(np.max(np.abs(ranks - quant))),
    )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--query",
        action="append",
        default=[],
        help="Optional 10 m task ID with a nonempty first-date ROI and another compatible site",
    )
    args = parser.parse_args()
    CACHE.mkdir(exist_ok=True)
    check(CACHE.resolve() == CACHE, "Unexpected cache link")
    with TemporaryDirectory(dir=CACHE) as tmp:
        db = sqlite3.connect(Path(tmp) / "pixel.sqlite")
        db.executescript("""
        CREATE TABLE cube(cid TEXT PRIMARY KEY,space TEXT,site TEXT,west REAL,north REAL,digest TEXT);
        CREATE TABLE layer(id INTEGER PRIMARY KEY,cid TEXT,slot INTEGER,first TEXT,last TEXT,UNIQUE(cid,slot));
        CREATE INDEX layer_window ON layer(first,last,cid);
        CREATE INDEX compatible ON cube(space,site);
        CREATE VIRTUAL TABLE footprint USING rtree(id,x0,x1,y0,y1);
        CREATE TABLE provenance(job TEXT PRIMARY KEY,cid TEXT,source_npz_sha256 TEXT);
        """)
        count = 0
        for p in sorted(RUNS.glob("ep_*/task.json")):
            row = task(p.parent.name)
            if row["status"] != "succeeded" or row["kind"] not in (
                "olmoearth",
                "tessera",
            ):
                continue
            if row["earth"]["shape"] not in ([5, 128, 128, 128], [128, 128, 128]):
                continue
            add(db, row)
            count += 1
        check(count > 0, "Run a successful 10 m OlmoEarth or TESSERA job first")
        db.commit()
        check(
            db.execute("PRAGMA integrity_check").fetchone() == ("ok",),
            "sqlite integrity",
        )
        result = {
            "jobs": count,
            "cubes": db.execute("SELECT count(*) FROM cube").fetchone()[0],
            "layers": db.execute("SELECT count(*) FROM layer").fetchone()[0],
            "sites": db.execute("SELECT count(distinct site) FROM cube").fetchone()[0],
            "trials": [trial(db, uid) for uid in args.query],
        }
        db.close()
        (Path(tmp) / "pixel.sqlite").replace(CACHE / "pixel.sqlite")
    result["store_bytes"] = sum(p.stat().st_size for p in CACHE.rglob("*") if p.is_file())
    save(OUT / "pixel-replay.json", result)
    print({k: v for k, v in result.items() if k != "trials"})
    for v in result["trials"]:
        print(
            v["space"]["pack"],
            v["replay_max_abs"],
            v["candidates"],
            v["top4_block_recall_at_10"],
            v["fp16_gallery_recall_at_10"],
            v["exact_top10"][0],
        )


if __name__ == "__main__":
    main()
