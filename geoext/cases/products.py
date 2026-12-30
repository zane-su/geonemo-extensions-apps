"""GIS-ready derivatives, checked against the unmodified GeoNeMo outputs."""

from __future__ import annotations

import csv
import math
from datetime import datetime

import numpy as np
import rasterio as rio
from PIL import Image
from rasterio.features import rasterize, shapes
from rasterio.transform import from_bounds
from rasterio.warp import Resampling, reproject, transform_bounds, transform_geom
from shapely import make_valid
from shapely.geometry import MultiPolygon, mapping, shape
from shapely.geometry.polygon import orient

from geoext.settings import save

from . import check, digest, read

CRS = "EPSG:6933"
CHANGE_COLORS = {0: (221, 235, 233), 1: (224, 60, 41)}
PAIR_COLORS = {1: (87, 144, 217), 2: (239, 159, 64), 3: (16, 123, 119)}


def bounds_of(path):
    with rio.open(path) as ds:
        return transform_bounds(ds.crs, CRS, *ds.bounds, densify_pts=21)


def projected_mask(path, grid, transform):
    out = np.zeros((grid["height"], grid["width"]), dtype=np.uint8)
    with rio.open(path) as ds:
        reproject(
            source=ds.dataset_mask(),
            destination=out,
            src_transform=ds.transform,
            src_crs=ds.crs,
            dst_transform=transform,
            dst_crs=CRS,
            src_nodata=0,
            dst_nodata=0,
            resampling=Resampling.nearest,
        )
    return out > 0


def classified(path, values, transform, palette, description):
    with rio.open(
        path,
        "w",
        driver="GTiff",
        width=values.shape[1],
        height=values.shape[0],
        count=1,
        crs=CRS,
        transform=transform,
        dtype="uint8",
        nodata=255,
        compress="deflate",
    ) as ds:
        ds.write(values, 1)
        ds.set_band_description(1, description)
        ds.write_colormap(1, {**palette, 255: (0, 0, 0, 0)})
    with rio.open(path) as ds:
        check(
            ds.crs.to_epsg() == 6933
            and ds.transform.almost_equals(transform)
            and np.array_equal(values, ds.read(1))
            and np.array_equal(values != 255, ds.dataset_mask() > 0),
            "GIS 分类栅格回读失败",
        )


def valid_geometry(raw):
    # Eight-connected components may touch at a corner. Preserve them as a
    # single feature containing valid polygon parts without a self-crossing ring.
    g = make_valid(shape(raw))
    if g.geom_type == "Polygon":
        return orient(g)
    parts = [orient(p) for p in g.geoms if p.geom_type == "Polygon"]
    out = MultiPolygon(parts)
    check(
        out.is_valid and not out.is_empty and math.isclose(g.area, out.area, abs_tol=0.001),
        "矢量化后的变化轮廓有误",
    )
    return out


def regions_geojson(path, changed, transform, reference, minimum):
    pending = dict(enumerate(reference, 1))
    features = []
    for raw, _ in shapes(
        changed.astype("uint8"), mask=changed, transform=transform, connectivity=8
    ):
        geom = valid_geometry(raw)
        count = round(geom.area / abs(transform.a * transform.e))
        if count < minimum:
            continue
        bounds = transform_bounds(CRS, "EPSG:4326", *geom.bounds, densify_pts=21)
        candidates = [
            i
            for i, r in pending.items()
            if r["pixel_count"] == count and np.allclose(r["bbox_wgs84"], bounds, atol=1e-7, rtol=0)
        ]
        check(len(candidates) == 1, "局部轮廓与官方区域边界不一致")
        i = candidates[0]
        row = pending.pop(i)
        projected = transform_geom(CRS, "EPSG:4326", mapping(geom), precision=10)
        check(shape(projected).is_valid, "经纬度坐标下的几何无效")
        features.append(
            {
                "type": "Feature",
                "id": i,
                "geometry": projected,
                "properties": {
                    "region": i,
                    "pixel_count": count,
                    "area_m2": row["area_km2"] * 1e6,
                    "mean_severity": row["mean_severity"],
                    "maximum_severity": row["maximum_severity"],
                },
            }
        )
    check(not pending, "变化区域有遗漏")
    save(path, {"type": "FeatureCollection", "features": sorted(features, key=lambda f: f["id"])})
    loaded = read(path)["features"]
    count = sum(r["pixel_count"] for r in reference)
    if loaded:
        mask = rasterize(
            [(transform_geom("EPSG:4326", CRS, f["geometry"]), 1) for f in loaded],
            out_shape=changed.shape,
            transform=transform,
            dtype="uint8",
        ).astype(bool)
        check(
            not (mask & ~changed).any() and int(mask.sum()) == count, "区域回投影与变化掩膜不一致"
        )
    return count


def export_change(folder, real, result):
    d = result["data"]
    grid = d["grid"]
    inputs = read(real / "port-change-input.json")
    files = [real / inputs[key]["file"] for key in ("before", "after")]
    box = bounds_of(files[0])
    check(
        grid["crs"] == CRS
        and bounds_of(files[1]) == box
        and np.allclose(
            transform_bounds(CRS, "EPSG:4326", *box, densify_pts=21),
            d["analysis_bounds_wgs84"],
            rtol=0,
            atol=1e-7,
        ),
        "变化分析的真实网格不一致",
    )
    tr = from_bounds(*box, grid["width"], grid["height"])
    valid = [projected_mask(file, grid, tr) for file in files]
    both = valid[0] & valid[1]
    with Image.open(real / "change-out/change-mask.png") as image:
        changed = np.asarray(image.getchannel("A")) > 0
    check(
        not (changed & ~both).any()
        and int(both.sum()) == d["quality"]["observable_pixels"]
        and int(changed.sum()) == d["measurement"]["changed_pixels"]
        and math.isclose(abs(tr.a * tr.e), grid["pixel_area_m2"]),
        "独立复核的变化计数不一致",
    )
    values = np.where(both, changed, 255).astype("uint8")
    classified(
        folder / "change.tif",
        values,
        tr,
        CHANGE_COLORS,
        "0 below threshold, 1 changed, 255 unobservable",
    )
    count = regions_geojson(
        folder / "regions.geojson", changed, tr, d["regions"], inputs["minimum_region_pixels"]
    )
    return {
        "region_pixels": count,
        "small_component_pixels": int(changed.sum()) - count,
        "minimum_region_pixels": inputs["minimum_region_pixels"],
        "connectivity": 8,
        "class_codes": {"0": "below_threshold", "1": "changed", "255": "unobservable"},
    }


def export_match(folder, real, result):
    d = result["masks"]["data"]
    grid = d["grid"]
    check(d["target_crs"] == CRS, "重叠网格投影不同")
    tr = from_bounds(*d["analysis_bounds"], grid["width"], grid["height"])
    optical, sar = [projected_mask(real / r["file"], grid, tr) for r in d["rasters"]]
    values = optical.astype("uint8") + 2 * sar.astype("uint8")
    count = np.bincount(values.ravel(), minlength=4).tolist()
    check(
        count[3] == d["valid_overlap_pixels"]
        and sum(count[1:]) == d["valid_union_pixels"]
        and math.isclose(count[3] / sum(count[1:]), d["valid_mask_iou"]),
        "有效范围与官方输出不同",
    )
    values[values == 0] = 255
    classified(
        folder / "overlap.tif",
        values,
        tr,
        PAIR_COLORS,
        "1 EO only, 2 SAR only, 3 both, 255 neither",
    )
    return {
        "eo_only": count[1],
        "sar_only": count[2],
        "both": count[3],
        "neither": count[0],
        "class_codes": {"1": "eo_only", "2": "sar_only", "3": "both", "255": "neither"},
    }


def export_water(folder, water):
    with (folder / "water.csv").open("x", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(
            (
                "station_id",
                "time_utc",
                "height_m_MLLW",
                "prediction_m_MLLW",
                "residual_m",
                "flags",
                "role",
            )
        )
        for i, row in enumerate(water["hourly"]):
            utc = datetime.fromisoformat(row["t"]).isoformat() + "Z"
            writer.writerow(
                (
                    water["station"]["id"],
                    utc,
                    row["v"],
                    row["prediction"],
                    row["residual"],
                    row["f"],
                    "current" if i == len(water["hourly"]) - 1 else "history",
                )
            )


def export(root, results):
    folder, real = root / "gis", root / "port"
    folder.mkdir()
    meta = {}
    if "change" in results:
        meta["change"] = export_change(folder, real, results["change"]["real"])
    if "match" in results:
        meta["match"] = export_match(folder, real, results["match"]["real"])
    if "water" in results:
        export_water(folder, results["water"])
    meta["sha256"] = {x.name: digest(x) for x in sorted(folder.iterdir())}
    save(folder / "products.json", meta)
    return meta
