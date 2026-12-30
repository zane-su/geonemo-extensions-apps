"""Geo-referenced time series. Quality, scoring masks and source imagery have separate roles."""

from collections import defaultdict
from datetime import date

import numpy as np
import rasterio
from rasterio.warp import transform

from geoext.lab import check, read, sha

from .prepare_multi import SENSORS, SOURCES
from .quality_cpu import measure

CROPS = (
    "background meadow soft_winter_wheat corn winter_barley winter_rapeseed spring_barley "
    "sunflower grapevine beet winter_triticale winter_durum_wheat fruits_vegetables_flowers "
    "potatoes leguminous_fodder soybeans orchard mixed_cereal sorghum void"
).split()
FIELDS = {
    "pastis": [
        "RGB",
        "Sentinel-2 L2A 10 bands",
        "Sentinel-1 ascending VV/VH (dB)",
        "Sentinel-1 descending VV/VH (dB)",
        "crop class + parcel ID",
    ],
    "cloudsen": ["RGB", "Sentinel-2 L1C 13 bands", "CM1 expert cloud/shadow mask"],
}


def sources(root):
    d = read(root / "sources.json")
    check(
        (d["repo"], d["revision"], d["license"]) == SOURCES[root.name],
        "unknown benchmark revision",
    )
    for entry in d["files"]:
        path = root / entry["name"]
        check(
            root in path.resolve().parents
            and path.resolve() == path
            and path.stat().st_size == entry["bytes"]
            and sha(path) == entry["sha256"],
            "unexpected source file",
        )
    return d["rows"]


def rgb(bands, start):
    return (
        np.rint(np.clip(bands[[start + 2, start + 1, start]].astype(float) / 3000, 0, 1) * 255)
        .astype(np.uint8)
        .transpose(1, 2, 0)
    )


def grid(epsg, x, y, n):
    return dict(
        crs=f"EPSG:{epsg}",
        transform=[10, 0, x, 0, -10, y],
        bounds=[x, y - 10 * n, x + 10 * n, y],
    )


def pastis_grid(f):
    pts = f["geometry"]["coordinates"]
    ring = pts[0][0] if f["geometry"]["type"] == "MultiPolygon" else pts[0]
    epsg = 32600 + int(f["properties"]["TILE"][1:3])
    x, y = transform(2154, epsg, *zip(*ring))
    west, north = min(x), max(y)
    corners = {(round(a - west, 3), round(north - b, 3)) for a, b in zip(x, y)}
    check(corners == {(0, 0), (1280, 0), (0, 1280), (1280, 1280)}, "invalid 10 m patch")
    return grid(epsg, west, north, 128)


def ndvi(bands, mask):
    red, nir = bands[[2, 6]].astype("float32")
    ok = (mask == 0) & (red > 0) & (nir > 0)
    return dict(
        ndvi_pixels=int(ok.sum()),
        ndvi_median=round(float(np.median((nir[ok] - red[ok]) / (nir[ok] + red[ok]))), 5)
        if ok.any()
        else None,
    )


def radar(cube, days):
    return [
        {
            "date": day.isoformat(),
            "vv_db": round(float(np.median(v[0].astype("float32"))), 4),
            "vh_db": round(float(np.median(v[1].astype("float32"))), 4),
        }
        for day, v in zip(days, cube, strict=True)
    ]


def nearest(days, day):
    return min(range(len(days)), key=lambda i: (abs((days[i] - day).days), days[i]))


def pastis(root):
    for f in sources(root):
        p = f["properties"]
        site = str(p["ID_PATCH"])
        cubes, days = {}, {}
        for sensor in SENSORS:
            d = p["dates-" + sensor]
            t = days[sensor] = [date.fromisoformat(str(d[str(i)])) for i in range(len(d))]
            x = cubes[sensor] = np.load(
                root / f"DATA_{sensor}/{sensor}_{site}.npy", allow_pickle=False
            )
            check(
                sorted(set(t)) == t
                and x.shape == (len(t), 10 if sensor == "S2" else 3, 128, 128)
                and np.isfinite(x).all(),
                "invalid dates or pixels",
            )
        target = np.load(root / f"ANNOTATIONS/TARGET_{site}.npy", allow_pickle=False)[0]
        parcels = np.load(root / f"ANNOTATIONS/ParcelIDs_{site}.npy", allow_pickle=False)
        check(
            target.shape == parcels.shape == (128, 128) and np.isin(target, range(20)).all(),
            "invalid labels",
        )
        counts = np.bincount(target.ravel(), minlength=20)
        dominant = int(np.argmax(counts[1:19])) + 1
        check(counts[dominant] > 0, "no crop labels for this site")
        series = {
            "S1A": radar(cubes["S1A"], days["S1A"]),
            "S1D": radar(cubes["S1D"], days["S1D"]),
            "S2": [],
        }
        # Four illustrative dates. Use no reference label to choose them.
        best = {}
        for i, day in enumerate(days["S2"]):
            b = cubes["S2"][i]
            a = {"rgb": rgb(b, 0), "s2": b}
            q = measure(a, (2, 1, 6))
            series["S2"].append(
                dict(
                    date=day.isoformat(),
                    clear_pct=q["clear_pct"],
                    cloud_pct=q["cloud_pct"],
                    **ndvi(b, a["cloud_mask"]),
                )
            )
            if not date(2018, 10, 1) <= day < date(2019, 10, 1):
                continue
            season = (day.year * 12 + day.month - 1) // 3
            if season not in best or q["clear_pct"] > best[season][0]["clear_pct"]:
                best[season] = (q, a, day)
        check(len(best) == 4, "incomplete seasonal coverage")
        print("pastis", site, len(series["S2"]), flush=True)
        for q, a, day in best.values():
            meta = dict(
                name=f"{site}_{day}",
                scene=site,
                region=p["TILE"],
                fold=p["Fold"],
                date=day.isoformat(),
                split={4: "val", 5: "test"}.get(p["Fold"], "train"),
                label=CROPS[dominant],
                labeled=True,
                **pastis_grid(f),
            )
            for sensor, key in [("S1A", "s1"), ("S1D", "s1d")]:
                j = nearest(days[sensor], day)
                a[key] = cubes[sensor][j, :2]
                meta[sensor.lower() + "_date"] = days[sensor][j].isoformat()
            q["radar_valid_pct"] = float(100 * np.mean(np.isfinite(a["s1"]).all(axis=0)))
            a.update(crop_class=target, parcel_id=parcels)
            yield dict(meta, _quality=q, _series=series), a


def cloud_report(pred, cm1):
    included = pred != 255
    valid = int(included.sum())
    cloud = np.isin(pred, [1, 2])
    truth = np.isin(cm1, [1, 2])
    intersection = int((included & cloud & truth).sum())
    union = int((included & (cloud | truth)).sum())
    return dict(
        expert_cloud_pct=round(float(truth[included].mean()) * 100, 6) if valid else None,
        valid_pixels=valid,
        intersection=intersection,
        union=union,
        cloud_iou=round(intersection / union, 6) if union else None,
    )


def cloudsen(root):
    groups = defaultdict(list)
    for r in sources(root):
        groups[r["roi_id"]].append(r)
    for site, rows in groups.items():
        items, series = [], []
        for r in sorted(rows, key=lambda x: x["s2_date"]):
            name = r["datapoint_id"]
            with rasterio.open(root / (name + ".jp2")) as ds:
                m = [float(i) for i in r["proj_transform"].split(",")]
                check(
                    ds.crs.to_epsg() == r["proj_epsg"]
                    and list(ds.transform)[:6] == m
                    and ds.shape == (512, 512)
                    and ds.count == 15,
                    "invalid CloudSEN grid",
                )
                stack = ds.read()
            check(
                not stack[:, 509:, :].any() and not stack[:, :, 509:].any(),
                "unexpected padding",
            )
            b = stack[:13, :509, :509]
            cm1 = stack[13, :509, :509]
            check(np.isin(cm1, [0, 1, 2, 3]).all(), "invalid expert classes")
            freq = np.bincount(cm1.ravel().astype(int), minlength=4) / cm1.size * 100
            expected = [r[k + "_percentage"] for k in ["clear", "thick", "thin", "cloud_shadow"]]
            # Metadata percentages are integer summaries, possibly including the 3-pixel
            # margin. Compare within rounding + padding. Score only unpadded CM1 pixels.
            check(
                np.max(np.abs(freq - expected)) <= 1 + 100 * (1 - (509 / 512) ** 2),
                "expert mask differs from metadata",
            )
            a = {"rgb": rgb(b, 1), "s2": b, "expert_cloud": cm1.astype(np.uint8)}
            q = measure(a, (3, 2, 7))
            day = r["s2_date"][:10]
            meta = dict(
                name=name,
                scene=site,
                region=r["equi_zone"],
                date=day,
                split={"validation": "val", "test": "test"}[r["split"]],
                labeled=True,
                **grid(r["proj_epsg"], m[2], m[5], 509),
            )
            series.append(
                dict(
                    date=day,
                    cloud_pct=q["cloud_pct"],
                    clear_pct=q["clear_pct"],
                    **cloud_report(a["cloud_mask"], cm1),
                )
            )
            items.append((dict(meta, _quality=q), a))
        check(
            len(items) == 5
            and len({(m["crs"], tuple(m["bounds"]), m["split"]) for m, _ in items}) == 1,
            "unmatched time series",
        )
        print("cloudsen", site, flush=True)
        for meta, a in items:
            yield dict(meta, _series={"S2": series}), a
