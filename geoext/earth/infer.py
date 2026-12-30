"""One isolated CPU worker per job. Results never overwrite another run or CLI experiment."""

import os
import sys

import numpy as np
from PIL import Image

from geoext.lab import BASE, RESULTS, check, read, save, sha
from geoext.scene import name_at, records
from geoext.settings import PLATFORM

from . import ART, DAYS, artifact, run_dir, site, sites, task

RGB = BASE.parent / "data/rgb"


def image(location, day):
    r = sites()[location][day]
    name = name_at(r["chip_row"], r["chip_col"])
    path = RGB / r["product_uri"] / name
    check(sha(path) == read(ART / "preview-sha256.json")[day + "/" + name], "Preview changed")
    with Image.open(path) as im:
        check(im.size == (128, 128), "Wrong grid")
        return im.convert("RGB")


def frame(folder, location, day, n, output=None, **values):
    record = sites()[location][day]
    rgb = image(location, day)
    src = f"source-{n}.png"
    rgb.save(folder / src)
    if output is not None:
        output.save(folder / f"layer-{n}.png")
    return dict(
        site=location,
        date=day,
        lat=record["center_lat"],
        lon=record["center_lon"],
        source=src,
        layer=f"layer-{n}.png" if output is not None else src,
        chip_id=record["chip_id"],
        product=record["product_uri"],
        **values,
    )


def inherited(spec):
    if "mask" not in spec:
        return {}
    row = task(spec["mask"])
    with np.load(artifact(row, "data.npz"), allow_pickle=False) as arrays:
        return {f["date"]: arrays[f["date"]] for f in row["earth"]["frames"]}


def boundary(mask, day, location):
    import rasterio
    from affine import Affine
    from rasterio.features import shapes
    from rasterio.warp import transform_geom

    r = sites()[location][day]
    base = PLATFORM / "data/safe" / r["product_uri"]
    (path,) = base.glob("GRANULE/*/IMG_DATA/R10m/*_B04_10m.jp2")
    with rasterio.open(path) as ds:
        check(ds.crs.to_epsg() == 32611 and ds.res == (10.0, 10.0), "Unexpected projection")
        tr = ds.transform * Affine.translation(r["chip_col"], r["chip_row"])
        rows = []
        for shape, value in shapes(mask.astype("uint8"), mask=mask, transform=tr):
            geom = transform_geom(ds.crs, "EPSG:4326", shape, precision=8)
            rows.append(
                {"type": "Feature", "properties": {"date": day, "site": location}, "geometry": geom}
            )
        return rows


def segment(name, spec, folder):
    location = spec["site"]
    text = spec.get("text")
    previous = inherited(spec)
    if name == "sam":
        from geoext.lab.segment import infer, load

        model, proc, meta = load()
    else:
        from geoext.lab import sam3

        sam3.torch.set_num_threads(8)
        sam3.torch.set_num_interop_threads(1)
        meta = sam3.preflight()
        model, proc = sam3.load("text" if text else "box")
    frames = []
    masks = {}
    geo = []
    for i, day in enumerate(spec["days"]):
        im = image(location, day)
        box = spec.get("boxes", {}).get(day)
        if previous:
            y, x = np.where(previous[day])
            box = [int(x.min()), int(y.min()), int(x.max() + 1), int(y.max() + 1)]
        scores = []
        if name == "sam":
            values = infer(model, proc, im, [box])
        elif text:
            values, scores, _ = sam3.concept(model, proc, im, text)
        else:
            values, scores = sam3.boxed(model, proc, im, [box])
        check(values.dtype == np.bool_ and values.shape[1:] == (128, 128), "Wrong mask")
        mask = values.any(axis=0)
        masks[day] = mask
        masks[day + "_instances"] = values
        geo.extend(boundary(mask, day, location))
        a = np.array(im)
        a[mask] = 0.48 * a[mask] + 0.52 * np.array([20, 226, 197])
        pad = np.pad(mask, 1)
        inner = mask & pad[1:-1, 2:] & pad[1:-1, :-2] & pad[2:, 1:-1] & pad[:-2, 1:-1]
        a[mask & ~inner] = [245, 227, 61]
        num = int(mask.sum())
        frames.append(
            frame(
                folder,
                location,
                day,
                i,
                Image.fromarray(a),
                box=box,
                scores=scores,
                pixels=num,
                area_m2=100 * num,
                instances=len(values) if text else None,
            )
        )
    np.savez_compressed(folder / "data.npz", **masks)
    save(folder / "masks.geojson", {"type": "FeatureCollection", "features": geo})
    return {
        "revision": meta["revision"],
        "frames": frames,
        "metric": "mask",
        "nonempty": sum(f["pixels"] > 0 for f in frames),
        "concept_threshold": 0.30 if text else None,
    }


def find(spec, folder):
    import torch

    from geoext.lab.harbor import MODEL_ID
    from geoext.lab.retrieval import load

    query = spec["site"]
    opts = spec["args"]
    day = opts["date"]
    gallery = RESULTS / (MODEL_ID + ".npy")
    meta = read(gallery.with_suffix(".json"))
    entries = records()
    check(
        meta["manifest"] == sha(ART / "preview-sha256.json")
        and meta["sha256"] == sha(gallery)
        and meta["rows"] == [r["chip_id"] for r in entries],
        "Index mismatch",
    )
    vectors = np.load(gallery, allow_pickle=False)
    model, transform, dim, source = load("dinov3")
    check(
        vectors.shape == (len(entries), dim)
        and source["revision"] == meta["model"]["revision"]
        and source["weights"] == meta["model"]["weights"],
        "DINO release changed",
    )
    with torch.inference_mode():
        v = model(transform(image(query, day))[None])
        v = torch.nn.functional.normalize(v.float(), dim=1).numpy()[0]
    scores = vectors @ v
    own = meta["rows"].index(sites()[query][day]["chip_id"])
    check(np.isfinite(scores).all() and scores[own] > 0.999, "Index self check failed")
    frames = []
    hits = []
    for idx in np.argsort(-scores, kind="stable"):
        r = entries[idx]
        location = site(r)
        if (
            idx == own
            or (opts["scope"] == "same_site" and location != query)
            or (opts["scope"] == "other_sites" and location == query)
        ):
            continue
        frames.append(
            frame(
                folder,
                location,
                r["sensing_time"][:10],
                len(frames),
                cosine=round(float(np.clip(scores[idx], -1, 1)), 6),
            )
        )
        hits.append(idx)
        if len(frames) == opts["k"]:
            break
    np.savez_compressed(folder / "data.npz", query=v, neighbors=vectors[hits], scores=scores[hits])
    return {
        "revision": source["revision"],
        "frames": frames,
        "metric": "rank",
        "shape": [dim],
        "gallery": len(entries),
        "reference": frame(folder, query, day, "ref"),
        "index_sha256": meta["sha256"],
    }


def features(name, spec, folder):
    # Reuse the exact v1.2 and v1.3 preprocessing and temporal validity checks of the CLI.
    import rasterio

    from geoext.lab import encoders as enc

    enc.torch.set_num_threads(8)
    enc.torch.set_num_interop_threads(1)
    loc = spec["site"]
    first = sites()[loc][DAYS[0]]
    y, x = first["chip_row"], first["chip_col"]
    mode = spec["args"].get("mode", "joint")
    with rasterio.Env(GDAL_NUM_THREADS="2", OPJ_NUM_THREADS="2"), enc.torch.inference_mode():
        if name == "tessera":
            result = enc.tessera(y, x)
        elif mode == "nano":
            result = enc.olmo(y, x)
        else:
            result = enc.olmo13(y, x, joint=mode == "joint")
    doc, bands, meta, values, valid, info = result
    check(
        doc["products"] == [r["product_uri"] for r in sites()[loc].values()]
        and values.shape[:-1] == valid.shape
        and valid.any()
        and np.isfinite(values[valid]).all()
        and np.all(np.linalg.norm(values[valid], axis=-1) > 0),
        "Feature validity",
    )
    values[~valid] = 0
    stack = values if values.ndim == 4 else values[None]
    ok = valid if valid.ndim == 3 else valid[None]
    prior = inherited(spec)
    areas = []
    for day in DAYS:
        if prior:
            area = prior.get(day, np.zeros((128, 128), dtype=bool))
        elif "boxes" in spec:
            a, b, c, d = spec["boxes"][day]
            area = np.zeros((128, 128), dtype=bool)
            area[b:d, a:c] = True
        else:
            area = np.ones((128, 128), dtype=bool)
        areas.append(area)
    areas = np.stack(areas)
    if len(stack) == 1:
        areas = areas.any(axis=0, keepdims=True)
    stride = 128 // ok.shape[1]
    if stride > 1:
        areas = areas.reshape(len(ok), 32, 4, 32, 4).mean(axis=(2, 4)) >= 0.5
    region = areas & ok
    supported = region.any(axis=(1, 2))
    check(supported.any(), "No supported region")
    j = int(np.where(supported)[0][0])
    ref = stack[j][region[j]].mean(axis=0)
    ref = ref / max(float(np.linalg.norm(ref)), 1e-9)
    sim = np.clip((stack @ ref) / np.maximum(np.linalg.norm(stack, axis=-1), 1e-9), -1, 1)
    sim[~ok] = 0
    lo, hi = np.percentile(sim[ok], [2, 98])
    frames = []
    for i, field in enumerate(sim):
        t = np.clip((field - lo) / max(hi - lo, 1e-6), 0, 1)
        palette = np.array([[28, 39, 99], [22, 144, 168], [240, 218, 92]])
        color = np.stack([np.interp(t, [0, 0.5, 1], col) for col in palette.T], axis=-1)
        color[~ok[i]] = np.array([44, 45, 49])
        heat = Image.fromarray(color.astype("uint8")).resize((128, 128), Image.Resampling.NEAREST)
        frames.append(
            frame(
                folder,
                loc,
                DAYS[i],
                i,
                heat,
                joint=len(stack) == 1,
                valid=int(ok[i].sum()),
                region_cells=int(region[i].sum()),
                mean=round(float(field[region[i]].mean()), 6) if supported[i] else None,
            )
        )
    np.savez_compressed(
        folder / "data.npz",
        features=values,
        valid=valid,
        region=region,
        similarity=sim,
        reference=ref,
    )
    return {
        "revision": meta["revision"],
        "frames": frames,
        "metric": "cosine",
        "shape": list(values.shape),
        "ref_date": DAYS[j] if len(stack) > 1 else "joint",
        "scale": [float(lo), float(hi)],
        "source_sha256": doc["sha256"],
        "bands": list(bands),
        "details": info,
    }


def main(uid):
    os.umask(0o077)
    row = task(uid)
    folder = run_dir(uid)
    name = row["kind"]
    spec = row["earth"]
    if name == "benchmark":
        from geoext.samples.compute import run

        result = run(spec, folder)
    elif name in ("sam", "sam3"):
        result = segment(name, spec, folder)
    elif name == "dinov3":
        result = find(spec, folder)
    else:
        result = features(name, spec, folder)
    save(
        folder / "summary.json",
        {"id": uid, "pack": name, "model": row["model"], "inputs": row["inputs"]} | spec | result,
    )
    note = [
        "# " + row["model"],
        "",
        uid,
        "",
        spec["site"],
        "",
        " · ".join(spec["days"]),
        "",
        "Evidence only. Segmentation is unlabelled. Cosine scores are not probabilities.",
        "",
        "Upstream runs: " + ", ".join(spec["parents"]),
    ]
    if name == "benchmark":
        note = [
            f"# {row['model']}",
            "",
            uid,
            spec["site"],
            spec["version"],
            "",
            "输入样本 " + ", ".join(spec["samples"]),
            "上游任务 " + ", ".join(spec["parents"]),
            "",
        ]
        note.extend(f"- {key}　{value}" for key, value in result["stats"].items())
        note.extend(["", "检索和筛选按图像统计。掩膜仅在有有效真值时评分。"])
    for f in result["frames"] if name != "benchmark" else []:
        metric = {
            k: f[k]
            for k in ["site", "pixels", "area_m2", "valid", "region_cells", "mean", "cosine"]
            if k in f
        }
        note.append("- " + ("joint" if f.get("joint") else f["date"]) + " " + str(metric))
    (folder / "finding.md").write_text("\n".join(note) + "\n")
    result["files"] = {
        p.name: sha(p)
        for p in folder.iterdir()
        if p.suffix in {".md", ".png", ".geojson", ".npz"} or p.name == "summary.json"
    }
    save(folder / "result.json", result)


if __name__ == "__main__":
    main(sys.argv[1])
