"""Publish immutable sample snapshots. There is no remote path or upload endpoint."""

import argparse
import fcntl
import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
import rasterio
from PIL import Image

from geoext.lab import CPU, DATA, bench, check, read, save, sha

from . import CURRENT, EMBED, KEY, STORE, active, asset, base, dataset, multi
from .quality_cpu import detector, measure

BUILTIN = {
    "pastis": ("PASTIS-R · 农田时序", "pastis"),
    "cloudsen": ("CloudSEN12+ · 云与云影", "cloudsen"),
    "eurosat": ("EuroSAT 100", "eurosat100"),
    "levir": ("LEVIR-Ship", "levir"),
    "flood": ("Sen1Floods11 · 原始六组", "flood"),
    "floodplus": ("Sen1Floods11 · 扩展验证集", "floodplus"),
}


def grid(ds):
    return {
        "crs": ds.crs.to_string(),
        "transform": list(ds.transform)[:6],
        "bounds": list(ds.bounds),
    }


def color(cube):
    return (
        np.rint(255 * np.clip(cube[[3, 2, 1]].astype("float32") / 3000, 0, 1))
        .astype("uint8")
        .transpose(1, 2, 0)
    )


def builtins(key):
    root = DATA / BUILTIN[key][1]
    if key in multi.FIELDS:
        yield from {"pastis": multi.pastis, "cloudsen": multi.cloudsen}[key](root)
    if key == "eurosat":
        with ZipFile(root / "EuroSAT100.zip") as z:
            names = {Path(n).stem: n for n in z.namelist() if n.endswith(".tif")}
            for meta, _ in bench.eurosat():
                with (
                    rasterio.MemoryFile(z.read(names[meta["name"]])) as mem,
                    mem.open() as ds,
                ):
                    bands = ds.read()
                    yield (
                        dict(meta, **grid(ds), labeled=True),
                        {"rgb": color(bands), "s2": bands},
                    )
    if key == "levir":
        for meta, image in bench.levir():
            yield (
                dict(
                    meta,
                    split="paired",
                    label="ship" if meta["positive"] else "background",
                    labeled=True,
                ),
                {"rgb": np.asarray(image)},
            )
    if key in {"flood", "floodplus"}:
        for row in bench.flood(root)["rows"]:
            name = row["name"]
            with rasterio.open(root / (name + "_S2Hand.tif")) as ds:
                bands = ds.read()
                # Use the band's declared name, not an assumed file order.
                idx = [ds.descriptions.index(b) for b in ("B4", "B3", "B2")]
                rgb = (
                    np.rint(np.clip(bands[idx].astype(float) / 3000, 0, 1) * 255)
                    .astype("uint8")
                    .transpose(1, 2, 0)
                )
                meta = dict(
                    name=name,
                    region=name.split("_")[0],
                    split="val",
                    label="water",
                    labeled=row["radar"]["evaluable_pixels"] > 0,
                    **grid(ds),
                )
            with rasterio.open(root / (name + "_S1Hand.tif")) as ds:
                radar = ds.read()
            with rasterio.open(root / (name + "_LabelHand.tif")) as ds:
                truth = ds.read(1)
            yield meta, {"rgb": rgb, "s1": radar, "s2": bands, "truth": truth}


def custom(key):
    root = DATA / key
    check(root.resolve() == root, "数据目录不能是链接")
    source = root / "manifest.json"
    check(not source.is_symlink() and source.is_file(), "需要本地 manifest.json")
    manifest = read(source)
    check(manifest["dataset"] == key and key not in BUILTIN, "数据集标识冲突")
    for info in manifest["samples"]:
        check(
            isinstance(info, dict) and {"image", "name", "sha256"} <= info.keys(),
            "样本缺少必要字段",
        )
        check(not Path(info["image"]).is_absolute(), "仅接受相对路径")
        file = root / info["image"]
        check(
            root in file.resolve().parents and file.resolve() == file and file.is_file(),
            "图片必须位于数据集目录",
        )
        check(sha(file) == info["sha256"], "RGB 摘要错误")
        with Image.open(file) as im:
            check(
                im.mode == "RGB" and im.width * im.height <= 4194304,
                "仅接受 4M 像元以内的 RGB",
            )
            a = np.asarray(im)
        meta = {
            k: info[k]
            for k in ("name", "split", "label", "region", "scene", "boxes_xyxy")
            if k in info
        }
        meta.setdefault("split", "pool")
        check(meta["split"] in {"pool", "val", "train", "test", "paired"}, "未知划分")
        check(
            all(
                isinstance(v, str) and re.fullmatch(r"[\w. -]{1,96}", v)
                for k, v in meta.items()
                if k != "boxes_xyxy"
            ),
            "非法元数据",
        )
        for x, y, u, v in meta.get("boxes_xyxy", []):
            check(0 <= x < u <= a.shape[1] and 0 <= y < v <= a.shape[0], "标注框越界")
        if "boxes_xyxy" in meta:
            meta["positive"] = bool(meta["boxes_xyxy"])
        yield dict(meta, labeled="label" in meta or "positive" in meta), {"rgb": a}


def encode(folder, model, ids):
    import torch

    from geoext.lab.retrieval import load

    fn, transform, dim, provenance = load(model)
    vectors = []
    with torch.inference_mode():
        for start in range(0, len(ids), 4):
            chunk = []
            for uid in ids[start : start + 4]:
                with np.load(folder / (uid + ".npz"), allow_pickle=False) as src:
                    chunk.append(transform(Image.fromarray(src["rgb"])))
            vectors.append(
                torch.nn.functional.normalize(fn(torch.stack(chunk)).float(), dim=1).numpy()
            )
    features = np.concatenate(vectors)
    check(
        features.shape == (len(ids), dim)
        and np.isfinite(features).all()
        and np.allclose(np.linalg.norm(features, axis=1), 1, atol=2e-6),
        "无效特征",
    )
    np.save(folder / (model + ".npy"), features, allow_pickle=False)
    save(
        folder / (model + ".json"),
        {
            "dimension": dim,
            "revision": provenance["revision"],
            "weights": provenance["weights"],
        },
    )


def publish(key):
    check(bool(re.fullmatch(KEY, key)), "非法数据集 ID")
    if key in BUILTIN:
        title, source = BUILTIN[key]
        origin = DATA / source / "sources.json"
        iterator = builtins(key)
    else:
        title = key
        origin = DATA / key / "manifest.json"
        iterator = custom(key)
    with TemporaryDirectory(dir=STORE) as tmp:
        folder = Path(tmp)
        rows = []
        seen = set()
        profiles = {}
        profile_files = {}
        layout = None
        native_sizes = set()
        for i, (meta, arrays) in enumerate(iterator, 1):
            check(meta["name"] not in seen, "样本重名")
            seen.add(meta["name"])
            uid = f"{key}_{i:03d}"
            rgb = Image.fromarray(arrays["rgb"])
            native_sizes.add(min(512, *rgb.size))
            quality = meta.pop("_quality", None) or measure(arrays)
            if "_series" in meta:
                series = meta.pop("_series")
                scene = meta["scene"]
                if scene not in profiles:
                    profiles[scene] = series
                    profile_files[scene] = f"series_{len(profiles):03d}.json"
                    save(folder / profile_files[scene], series)
                check(profiles[scene] == series, "inconsistent site series")
                meta["series_file"] = profile_files[scene]
            layout = layout or set(arrays)
            check(set(arrays) == layout, "inconsistent sample roles")
            row = dict(meta, quality=quality, sample_id=uid, width=rgb.width, height=rgb.height)
            # Keep native rasters for scoring, generate display-only thumbnails.
            np.savez_compressed(folder / (uid + ".npz"), **arrays)
            rgb.thumbnail((384, 384))
            rgb.save(folder / (uid + ".png"))
            rows.append(row)
        check(bool(rows), "空目录")
        ids = [r["sample_id"] for r in rows]
        save(folder / "ids.json", ids)
        encoders = {}
        for model in EMBED:
            subprocess.run(
                [CPU, "-B", "-m", "geoext.samples.ingest", "--encode", model, str(folder)],
                check=True,
            )
            encoders[model] = read(folder / (model + ".json"))
        caps = {"sample_rank": list(EMBED), "sample_segment": ["sam3", "sam"]}
        if all("scene" in r and "positive" in r and r["split"] in {"paired", "pool"} for r in rows):
            tally = Counter((r["scene"], r["positive"]) for r in rows)
            if len(tally) >= 4 and all(
                tally[r["scene"], v] == 1 for r in rows for v in (True, False)
            ):
                caps["sample_screen"] = list(EMBED)
        caps["sample_quality"] = ["visual"]
        method = {"method": "rgb-v1"}
        if "cloud_mask" in arrays:
            method = detector()[1]
            caps["sample_quality"] = (
                ["optical"] + (["radar"] if "s1" in arrays else []) + ["visual"]
            )
            if key in multi.FIELDS:
                check(len(native_sizes) == 1, "unexpected mixed optical grids")
                method = dict(method, patch_size=next(iter(native_sizes)))
        if {"truth", "s2", "s1", "cloud_mask"} <= layout:
            caps["sample_water"] = ["ndwi", "vv"]
        fields = {
            "s1": "Sentinel-1 VV/VH",
            "s2": "Sentinel-2 13 bands",
            "rgb": "RGB",
            "truth": "water mask",
        }
        dims = sorted({f"{r['width']}×{r['height']}" for r in rows})
        doc = {
            "schema": 1,
            "dataset": key,
            "title": title,
            "origin": sha(origin),
            "rows": rows,
            "encoders": encoders,
            "files": {
                f.name: sha(f)
                for f in sorted(folder.iterdir())
                if f.suffix in (".npy", ".npz", ".png") or f.name.startswith("series_")
            },
            "size": len(rows),
            "labeled": sum(r["labeled"] for r in rows),
            "dimensions": dims,
            "bands": multi.FIELDS.get(key) or [fields[k] for k in arrays if k in fields],
            "quality_method": method,
            "quality_summary": {
                "method": method["method"],
                "cloud_assessed": sum(r["quality"].get("cloud_pct") is not None for r in rows),
                "low_cloud": sum(
                    q.get("cloud_pct") is not None and q["cloud_pct"] <= 5 and q["clear_pct"] >= 90
                    for q in (r["quality"] for r in rows)
                ),
            },
            "capabilities": caps,
            "facets": {
                k: dict(Counter(r[k] for r in rows if k in r)) for k in ("label", "split", "region")
            },
            "boxes": sum(len(r.get("boxes_xyxy", [])) for r in rows),
        }
        if profiles:
            doc["timeseries"] = {
                "sites": len(profiles),
                "observations": dict(
                    Counter(
                        sensor
                        for profile in profiles.values()
                        for sensor, seq in profile.items()
                        for _ in seq
                    )
                ),
                "tool": "sample_profile",
            }
        save(folder / "manifest.json", doc)
        version = sha(folder / "manifest.json")
        dest = base(key, version)
        dest.parent.mkdir(exist_ok=True)
        if not dest.exists():
            folder.rename(dest)
        audit(key, version)
        return version


def audit(key, version):
    doc = dataset(key, version)
    ids = [r["sample_id"] for r in doc["rows"]]
    check(doc["size"] == len(ids) == len(set(ids)), "样本数量或编号异常")
    check(
        all(uid + suffix in doc["files"] for uid in ids for suffix in (".png", ".npz")),
        "缺少样本或预览",
    )
    for f in doc["files"]:
        asset(doc, f)
    for model in EMBED:
        x = np.load(asset(doc, model + ".npy"), allow_pickle=False, mmap_mode="r")
        check(
            x.shape == (doc["size"], doc["encoders"][model]["dimension"]),
            "向量索引与目录不匹配",
        )
        check(np.allclose(np.linalg.norm(x, axis=1), 1, atol=2e-6), "索引未归一化")
    print(key, doc["size"], doc["capabilities"], version, flush=True)


def versions(keys, directory):
    for key in keys or sorted(directory):
        check(re.fullmatch(KEY, key), "非法数据集 ID")
        for root in sorted((STORE / key).iterdir()):
            if re.fullmatch("[a-f0-9]{64}", root.name):
                d = dataset(key, root.name)
                print(
                    "*" if directory.get(key) == root.name else " ",
                    key,
                    d["size"],
                    root.name,
                    flush=True,
                )


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser()
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--encode", choices=EMBED, help=argparse.SUPPRESS)
    mode.add_argument("--check", action="store_true", help="校验当前清单、样本、预览和特征索引")
    mode.add_argument("--versions", action="store_true", help="列出历史版本，星号表示当前版本")
    mode.add_argument(
        "--activate",
        metavar="SHA256",
        help="校验后切换一个数据集的当前版本，其他版本保留",
    )
    p.add_argument("keys", nargs="*")
    args = p.parse_args()
    if args.encode:
        folder = Path(args.keys[0])
        check(folder.resolve().parent == STORE, "Invalid staging path")
        encode(folder, args.encode, read(folder / "ids.json"))
        return
    STORE.mkdir(parents=True, exist_ok=True)
    with (STORE / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        directory = active()
        if args.versions:
            versions(args.keys, directory)
            return
        if args.activate is not None:
            if len(args.keys) != 1 or not re.fullmatch("[a-f0-9]{64}", args.activate):
                p.error("切换版本需要完整 SHA256 和一个数据集名称")
            key = args.keys[0]
            audit(key, args.activate)
            save(CURRENT, {**directory, key: args.activate})
            return
        if args.check:
            for k in args.keys or directory:
                audit(k, directory[k])
            return
        for k in args.keys or BUILTIN:
            directory[k] = publish(k)
        save(CURRENT, directory)


if __name__ == "__main__":
    main()
