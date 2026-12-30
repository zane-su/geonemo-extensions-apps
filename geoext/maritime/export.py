"""Reconcile raw pages and the renderer table, then export all WGS84 candidates."""

from __future__ import annotations

import csv
import json
import os
import re
from contextlib import ExitStack

import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.transform import GCPTransformer
from rasterio.windows import Window

from geoext.settings import save

from . import BASE, BOX, COLLECTION, RECORDS, SIZE, check, current
from .render import OUT, digest, verify

WEST, SOUTH, EAST, NORTH = BOX
WIDTH, HEIGHT = 1760, 1664
PATCH_SIDE = 113
SHEET_COLS = 16
PER_SHEET = 384
ROW, COL = 7296, 9472
DATA = re.compile(r'<script id="report-data" type="application/json">(.*?)</script>', re.S)
COLUMNS = (
    "uid",
    "record_id",
    "acquired_at",
    "run_id",
    "sensor",
    "id",
    "classification",
    "lon",
    "lat",
    "source_column",
    "source_row",
    "in_port",
    "in_clay_query",
    "display_status",
    "confidence",
    "score_type",
    "calibrated",
    "objectness",
    "vessel_probability",
    "fishing_probability",
    "estimated_length_m",
    "model",
    "product",
    "source_sha256",
)


def read(path):
    return json.loads(path.read_text())


def inside(lon, lat):
    return WEST <= lon <= EAST and SOUTH <= lat <= NORTH


def query(pixel):
    return bool(pixel and COL <= pixel[0] < COL + SIZE and ROW <= pixel[1] < ROW + SIZE)


def rows_for(pages, table, info):
    page = pages[0]
    raw = [d for p in pages for d in p["detections"]]
    check(
        len(raw) == table["total"] == len(table["detections"]) == page["total"],
        "Missing report rows",
    )
    check(
        table["source"] == page["source"]
        and table["provenance"] == page["provenance"]
        and table["run_id"] == page["run_id"]
        and table["limitations"][: len(page["limitations"])] == page["limitations"],
        "Table differs",
    )
    rid = info["id"]
    check(
        rid == page["source"]["record_id"]
        and info["collection"] == COLLECTION
        and info["metadata"]["source_checksum"] == page["source"]["tree_sha256"],
        "Catalog mismatch",
    )
    is_s2 = page["sensor"] == "sentinel-2"
    for i, (d, item) in enumerate(zip(raw, table["detections"], strict=True), 1):
        check(
            item["sequence"] == i and all(item[k] == v for k, v in d.items()), "Modified candidate"
        )
        x, y = d["geometry"]["coordinates"]
        pixel = item.get("source_pixel")
        col, row = pixel or (None, None)
        yield dict(
            uid=rid + "_" + d["id"],
            record_id=rid,
            acquired_at=info["acquired_at"],
            run_id=page["run_id"],
            sensor=page["sensor"],
            lon=x,
            lat=y,
            source_column=col,
            source_row=row,
            in_port=inside(x, y),
            in_clay_query=query(pixel) if is_s2 else None,
            display_status=item["status"],
            model=page["provenance"]["model"],
            product=page["source"]["canonical_product_name"],
            source_sha256=page["source"]["tree_sha256"],
            **{k: v for k, v in d.items() if k != "geometry"},
        )


def locator(src, radar, stack):
    if radar:
        gcps, crs = src.gcps
        check(len(gcps) >= 3 and crs.to_epsg() == 4326, "Unexpected VV GCP profile")
        mapper = stack.enter_context(GCPTransformer(gcps))

        def position(lon, lat):
            r, c = mapper.rowcol(lon, lat, op=lambda a: a)
            return np.floor(np.asarray(c) + 1e-8).astype(int), np.floor(
                np.asarray(r) + 1e-8
            ).astype(int)
    else:
        check(src.crs.to_epsg() == 32611, "Unexpected S2 reference")
        utm = Transformer.from_crs(4326, src.crs, always_xy=True)
        m = ~src.transform

        def position(lon, lat):
            x, y = utm.transform(lon, lat)
            c, r = m * (np.asarray(x), np.asarray(y))
            return np.floor(c + 1e-9).astype(int), np.floor(r + 1e-9).astype(int)

    return position


def sample_grid(position, w, h):
    """Evaluate the same inverse mapping as the official report at each display pixel."""
    lon = WEST + (np.arange(w) + 0.5) * (EAST - WEST) / w
    lat = NORTH - (np.arange(h) + 0.5) * (NORTH - SOUTH) / h
    cols = np.zeros((h, w), dtype=np.int32)
    rows = np.zeros_like(cols)
    for offset in range(0, h, 64):
        xx, yy = np.meshgrid(lon, lat[offset : offset + 64])
        c, r = position(xx.ravel(), yy.ravel())
        cols[offset : offset + 64] = c.reshape(xx.shape)
        rows[offset : offset + 64] = r.reshape(xx.shape)
    return cols, rows


def pixels(dataset, grid):
    cc, rr = grid
    x0 = int(cc.min())
    y0 = int(rr.min())
    x1 = int(cc.max()) + 1
    y1 = int(rr.max()) + 1
    check(
        0 <= x0 < x1 <= dataset.width and 0 <= y0 < y1 <= dataset.height,
        "Port falls outside this source",
    )
    chunk = dataset.read(1, window=Window(x0, y0, x1 - x0, y1 - y0), masked=True)
    data = chunk.filled(0)[rr - y0, cc - x0].astype(np.float32)
    return data, ~np.ma.getmaskarray(chunk)[rr - y0, cc - x0]


def surface(staging, manifest, records, radar):
    """Build a north-up review grid, with an unchanged native 128px sample for S2."""
    work = staging / "review"
    work.mkdir(mode=0o700, exist_ok=True)
    stretches = manifest["display"]["stretch"]
    descriptors = manifest["bands"]
    check(
        [x["band"] for x in descriptors] == (["VV"] if radar else ["B04", "B03", "B02"]),
        "Wrong band selection",
    )
    with ExitStack() as stack:
        stack.enter_context(rasterio.Env(GDAL_NUM_THREADS="1", GDAL_PAM_ENABLED="NO"))
        inputs = []
        for descriptor in descriptors:
            path = staging / descriptor["file"]
            check(
                path.resolve().parent == staging / "sources"
                and digest(path) == descriptor["sha256"],
                "Report source file has changed",
            )
            inputs.append(stack.enter_context(rasterio.open(path)))
        src = inputs[0]
        position = locator(src, radar, stack)
        if records:
            cc, rr = position(
                np.array([r["lon"] for r in records]), np.array([r["lat"] for r in records])
            )
            for c, r, d in zip(cc, rr, records, strict=True):
                if d["source_column"] is None:
                    check(
                        c < 0 or r < 0 or c >= src.width or r >= src.height,
                        "Reader unexpectedly skipped a point",
                    )
                else:
                    check((c, r) == (d["source_column"], d["source_row"]), "Source pixel mismatch")
        targets = [row for row in records if row["in_port"] and row["source_column"] is not None]
        names = [f"details-{i // PER_SHEET:03d}.png" for i in range(0, len(targets), PER_SHEET)]
        expected = ({"port.png"} if radar else {"port.png", "chip.png"}) | set(names)
        cache = work / "layers.json"
        if cache.is_file():
            validated = read(cache)
            files = validated["files"]
            if (
                validated["manifest"] == digest(staging / "report/manifest.json")
                and validated["grid"] == [WIDTH, HEIGHT, *BOX]
                and validated.get("algorithm") == "native-nearest-v2"
                and set(files) == expected
                and all(
                    (work / k).is_file() and digest(work / k) == sha for k, sha in files.items()
                )
            ):
                return validated
        grid = sample_grid(position, WIDTH, HEIGHT)

        def project(data_grid):
            valid = np.ones(data_grid[0].shape, dtype=bool)
            channels = []
            for src, level, descriptor in zip(inputs, stretches, descriptors, strict=True):
                check(level["band"] == descriptor["band"], "Stretch order changed")
                data, mask = pixels(src, data_grid)
                valid &= mask
                if radar:
                    valid &= data > 0
                    data = 20 * np.log10(np.maximum(data, 1))
                lo, hi = level["low"], level["high"]
                channels.append(
                    np.round(255 * np.clip((data - lo) / (hi - lo), 0, 1)).astype(np.uint8)
                )
            image = channels[0] if radar else np.stack(channels, axis=-1)
            image[~valid] = 0
            return Image.fromarray(image), int(valid.sum())

        layer, valid_count = project(grid)
        layer.save(work / "port.png", compress_level=3)
        files = {"port.png": digest(work / "port.png")}
        if not radar:
            chip, _ = project(np.meshgrid(np.arange(COL, COL + SIZE), np.arange(ROW, ROW + SIZE)))
            chip.save(work / "chip.png")
            files["chip.png"] = digest(work / "chip.png")
        # Unresampled source windows for every port candidate, in original result order.
        # Assemble the native pixel indices first to limit each raster to one contiguous read per sheet.
        offsets = np.arange(PATCH_SIDE) - PATCH_SIDE // 2
        for sheet_index, name in enumerate(names):
            batch = targets[sheet_index * PER_SHEET : (sheet_index + 1) * PER_SHEET]
            length = ((len(batch) + SHEET_COLS - 1) // SHEET_COLS) * SHEET_COLS
            padded = batch + [batch[-1]] * (length - len(batch))
            cx = np.array([r["source_column"] for r in padded]).reshape(-1, SHEET_COLS, 1, 1)
            cy = np.array([r["source_row"] for r in padded]).reshape(-1, SHEET_COLS, 1, 1)

            def flatten(data):
                return data.transpose((0, 2, 1, 3)).reshape(-1, PATCH_SIDE * SHEET_COLS)

            x, y = np.broadcast_arrays(cx + offsets, cy + offsets[:, None])
            sheet, _ = project((flatten(x), flatten(y)))
            for i in range(len(batch), length):
                x0, y0 = i % SHEET_COLS * PATCH_SIDE, i // SHEET_COLS * PATCH_SIDE
                sheet.paste(0, (x0, y0, x0 + PATCH_SIDE, y0 + PATCH_SIDE))
            sheet.save(work / name, compress_level=3)
            files[name] = digest(work / name)
        result = dict(
            algorithm="native-nearest-v2",
            manifest=digest(staging / "report/manifest.json"),
            grid=[WIDTH, HEIGHT, *BOX],
            valid_display_pixels=valid_count,
            files=files,
        )
        save(cache, result)
        return result


def write_candidates(rows, folder, stem="candidates"):
    features = []
    with (folder / (stem + ".csv")).open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
            features.append(
                dict(
                    type="Feature",
                    id=row["uid"],
                    geometry=dict(type="Point", coordinates=[row["lon"], row["lat"]]),
                    properties={k: v for k, v in row.items() if k not in ("lon", "lat")},
                )
            )
    save(folder / (stem + ".geojson"), dict(type="FeatureCollection", features=features))
    with (folder / (stem + ".csv")).open(encoding="utf-8-sig") as file:
        written = list(csv.DictReader(file))
    restored = read(folder / (stem + ".geojson"))["features"]
    check(len({row["uid"] for row in rows}) == len(rows), "Duplicate export identity")
    for row, a, b in zip(rows, written, restored, strict=True):
        check(
            a["uid"] == b["id"] == row["uid"]
            and b["geometry"]["coordinates"] == [row["lon"], row["lat"]]
            and float(a["confidence"]) == row["confidence"] == b["properties"]["confidence"],
            "Bad export",
        )


def process(record):
    work = current(record)
    proof = read(work / "proof.json")
    check(proof["pages_sha256"] == digest(work / "pages.json"), "Untrusted pages")
    pages = read(work / "pages.json")
    staging = OUT / record / work.name
    manifest = verify(staging, pages)
    table = json.loads(DATA.search((staging / "report/report.html").read_text()).group(1))
    check(table["limitations"] == manifest["limitations"], "Missing renderer limitations")
    info = read(work.parent / "catalog.json")["record"]
    source = read(BASE / "runs" / work.name / "metrics.json")
    radar = record.startswith("s1-")
    rows = list(rows_for(pages, table, info))
    check(len(rows) == proof["count"] == source["candidates"], "Count differs from raw result")
    review = surface(staging, manifest, rows, radar)
    write_candidates(rows, staging / "review")
    port = [r for r in rows if r["in_port"]]
    previous = [r for r in rows if r["in_clay_query"]]
    summary = dict(
        record_id=record,
        run_id=work.name,
        acquired_at=info["acquired_at"],
        platform=info["metadata"]["platform"],
        product=manifest["source"]["canonical_product_name"],
        model=manifest["detector_provenance"]["model"],
        sensor=pages[0]["sensor"],
        score_type="objectness" if radar else "detector_score",
        pages=len(pages),
        total=len(rows),
        port=len(port),
        port_box=list(BOX),
        full_ge_05=sum(r["confidence"] >= 0.5 for r in rows),
        full_ge_09=sum(r["confidence"] >= 0.9 for r in rows),
        port_ge_05=sum(r["confidence"] >= 0.5 for r in port),
        port_ge_09=sum(r["confidence"] >= 0.9 for r in port),
        clay_query=None if radar else len(previous),
        source_width=source["width"],
        source_height=source["height"],
        elapsed_seconds=source["elapsed_seconds"],
        peak_rss_gib=round(source["peak_rss_kib"] / 2**20, 2),
        manifest_sha256=review["manifest"],
        table_verified=True,
        all_source_pixels_verified=True,
        skipped=manifest["counts"]["skipped_candidates"],
        limits=manifest["limitations"],
        offline_replay=proof.get("offline_identical"),
    )
    save(staging / "review/summary.json", summary)
    print(
        "EXPORT", record, len(rows), "port", len(port), "query", summary["clay_query"], flush=True
    )
    return summary, rows


if __name__ == "__main__":
    import sys

    os.umask(0o077)
    for record in sys.argv[1:] or RECORDS:
        process(record)
