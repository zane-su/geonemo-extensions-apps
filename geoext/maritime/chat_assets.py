"""Isolated media work for local agents. The model cannot choose paths or scripts."""

from __future__ import annotations

import json
import os
import re
from argparse import ArgumentParser
from contextlib import ExitStack

import numpy as np
import rasterio
from PIL import Image

from geoext.pilink.maritime_files import (
    ARCHIVE,
    PREVIEWS,
    RUNS,
    UUID,
    VIEWS,
    checked_file,
    folder,
    publish,
    read,
    reference,
)

from . import RECORDS, check
from .export import DATA, locator, rows_for, surface
from .render import digest, render


def preview(rid):
    """Unmarked native-grid browse image, using the verified measurement stretch for that product."""
    ref = reference(rid)["run_id"]
    base = ARCHIVE / rid / ref
    manifest = read(checked_file(f"{rid}/{ref}/report/manifest.json"))
    dest = folder(PREVIEWS / rid)
    src = manifest["source"]
    check(src["record_id"] == rid and manifest["run_id"] == ref, "Report mismatch")
    is_sar = rid.startswith("s1")
    bands = manifest["bands"]
    check(
        [b["band"] for b in bands] == (["VV"] if is_sar else ["B04", "B03", "B02"]), "Wrong bands"
    )
    channels = []
    with ExitStack() as stack:
        stack.enter_context(rasterio.Env(GDAL_NUM_THREADS="1", GDAL_PAM_ENABLED="NO"))
        for band, level in zip(bands, manifest["display"]["stretch"], strict=True):
            path = base / band["file"]
            check(
                path.resolve().parent == base / "sources"
                and digest(path) == band["sha256"]
                and band["band"] == level["band"],
                "Source mismatch",
            )
            raster = stack.enter_context(rasterio.open(path))
            if not channels:
                w, h = raster.width, raster.height
                ratio = 1792 / max(w, h)
                size = (round(h * ratio), round(w * ratio))
                valid = np.ones(size, dtype=bool)
                grid = (w, h, raster.crs, raster.transform)
            check(
                (raster.width, raster.height, raster.crs, raster.transform) == grid,
                "Unaligned bands",
            )
            a = raster.read(1, out_shape=size, masked=True)
            valid &= ~np.ma.getmaskarray(a)
            v = a.filled(0).astype(np.float32)
            if is_sar:
                valid &= v > 0
                v = 20 * np.log10(np.maximum(v, 1))
            lo, hi = level["low"], level["high"]
            channels.append(np.round(255 * np.clip((v - lo) / (hi - lo), 0, 1)).astype(np.uint8))
        image = channels[0] if is_sar else np.stack(channels, axis=-1)
        image[~valid] = 0
        Image.fromarray(image).save(dest / "full.webp", quality=91)
    with Image.open(checked_file(f"{rid}/{ref}/review/port.png")) as tile:
        tile.thumbnail((880, 832))
        tile.save(dest / "port.webp", quality=91)
    publish(dest, ["full.webp", "port.webp"], source=src, grid=[w, h], archive_run=ref)
    print("PREVIEW", rid, w, h, flush=True)


def positions(rid, run):
    """Project exact WGS84 points to the source grid without rerendering a full report."""
    check(rid.startswith("s2-") and re.fullmatch(UUID, run), "Unsupported reference")
    from . import BASE

    result = read(BASE / "runs" / run / "result.json")
    ref = reference(rid)["run_id"]
    manifest = read(checked_file(f"{rid}/{ref}/report/manifest.json"))
    red = manifest["bands"][0]
    path = ARCHIVE / rid / ref / red["file"]
    check(
        result["run_id"] == run
        and result["source"] == manifest["source"]
        and red["band"] == "B04"
        and path.resolve().parent == ARCHIVE / rid / ref / "sources"
        and digest(path) == red["sha256"],
        "B04 or run identity changed",
    )
    rows = result["detections"]
    out = {}
    if rows:
        with ExitStack() as stack:
            stack.enter_context(rasterio.Env(GDAL_PAM_ENABLED="NO"))
            image = stack.enter_context(rasterio.open(path))
            grid = locator(image, False, stack)
            x, y = np.array([d["geometry"]["coordinates"] for d in rows]).T
            cols, lines = grid(x, y)
            out = {d["id"]: [int(c), int(r)] for d, c, r in zip(rows, cols, lines, strict=True)}
    print(json.dumps(dict(run_id=run, record_id=rid, positions=out)))


def local_report(rid, run):
    """Use the pinned local Skill renderer on every unchanged page of a newly submitted job."""
    check(re.fullmatch(UUID, run), "Invalid run ID")
    work = RUNS / run
    staging = VIEWS / rid / run
    info = read(work / "record.json")
    check(info["id"] == rid and read(work / "ticket.json")["record_id"] == rid, "Bad source")
    manifest = render(rid, work=work, output=VIEWS)
    table = json.loads(DATA.search((staging / "report/report.html").read_text()).group(1))
    check(manifest["limitations"] == table["limitations"], "Missing limitations")
    records = list(rows_for(read(work / "pages.json"), table, info))
    layers = surface(staging, manifest, records, rid.startswith("s1"))
    files = [
        "report/manifest.json",
        *[e["file"] for e in manifest["artifacts"]],
        *["review/" + name for name in layers["files"]],
    ]
    publish(staging, files, run_id=run, record_id=rid, count=len(records))


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser()
    parser.add_argument("action", choices=["preview", "report", "positions"])
    parser.add_argument("rid", nargs="?", choices=RECORDS)
    parser.add_argument("run", nargs="?")
    args = parser.parse_args()
    if args.action == "preview":
        for rid in [args.rid] if args.rid else RECORDS:
            preview(rid)
    elif args.action == "positions":
        positions(args.rid, args.run)
    else:
        local_report(args.rid, args.run)
