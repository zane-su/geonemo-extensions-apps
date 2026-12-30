"""One-time preparation of pinned, small optical/RTC windows and public tide observations.

Only this importer reads public sources. The runtime uses the signed-off local inventory.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode, urlsplit

import httpx
import numpy as np
import rasterio as rio
from rasterio.warp import transform_bounds
from rasterio.windows import Window, from_bounds

from geoext.settings import DATA, PLATFORM, REV, save

from . import (
    COLLECTION,
    DAY_A,
    DAY_B,
    INPUTS,
    LOCK,
    MEDIA,
    check,
    digest,
    read,
    verify_source_files,
)

RTC = "S1D_IW_GRDH_1SDV_20261014T135159_20261014T135224_005012_00978A_rtc"
S1_STAC = (
    "https://planetarycomputer.microsoft.com/api/stac/v1/collections/sentinel-1-rtc/items/" + RTC
)
S2_STAC = "https://earth-search.aws.element84.com/v1/collections/sentinel-2-l2a/items/"
GAUGE = "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter?" + urlencode(
    {
        "product": "hourly_height",
        "datum": "MLLW",
        "station": "9410660",
        "time_zone": "gmt",
        "units": "metric",
        "format": "json",
        "begin_date": "20260914",
        "end_date": "20261014",
        "application": "geonemo_amd_local",
    }
)
PREDICTIONS = GAUGE.replace("product=hourly_height", "product=predictions&interval=h")
CHIP = Window(8320, 6272, 128, 128)
S2_BANDS = ("B04", "B03", "B02")


def fetch(client, url):
    with client.stream("GET", url) as r:
        check(r.status_code == 200, f"{urlsplit(url).hostname} 返回 HTTP {r.status_code}")
        buf = bytearray()
        for chunk in r.iter_bytes():
            buf.extend(chunk)
            check(len(buf) < 2_000_000, "远程元数据超出上限")
    return json.loads(buf)


def raster_window(url, bounds, crs):
    """Let GDAL read just the TIFF directory and the intersecting COG blocks."""
    logging.getLogger("rasterio").setLevel(logging.CRITICAL)
    try:
        with (
            rio.Env(
                GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR",
                CPL_VSIL_CURL_USE_HEAD="NO",
                GDAL_HTTP_MAX_RETRY="2",
                GDAL_HTTP_RETRY_DELAY="1",
                GDAL_HTTP_TIMEOUT="25",
                GDAL_HTTP_CONNECTTIMEOUT="10",
                GDAL_HTTP_UNSAFESSL="NO",
                GDAL_HTTP_MAX_RETRY_TIME="50",
                GDAL_NUM_THREADS="1",
                PROJ_NETWORK="OFF",
            ),
            rio.open(url, driver="GTiff", sharing=False) as ds,
        ):
            check(ds.count == 1 and ds.crs and ds.width * ds.height < 2_000_000_000, "非预期源")
            box = transform_bounds(crs, ds.crs, *bounds) if ds.crs != crs else bounds
            win = from_bounds(*box, transform=ds.transform)
            x, y = math.floor(win.col_off + 1e-6), math.floor(win.row_off + 1e-6)
            right = math.ceil(win.col_off + win.width - 1e-6)
            bottom = math.ceil(win.row_off + win.height - 1e-6)
            check(
                0 <= x < right <= ds.width
                and 0 <= y < bottom <= ds.height
                and max(right - x, bottom - y) <= 256,
                "请求窗口超出有效范围",
            )
            window = Window(x, y, right - x, bottom - y)
            arr = ds.read(1, window=window, masked=True)
            return (
                arr,
                ds.crs,
                ds.window_transform(window),
                {
                    "column": x,
                    "row": y,
                    "width": right - x,
                    "height": bottom - y,
                    "native_shape": [ds.height, ds.width],
                },
            )
    except Exception as exc:  # noqa: BLE001 - prevent leaking transient tokens in GDAL error text
        # Never forward signed URLs, request headers or GDAL network errors.
        raise RuntimeError(
            f"远端栅格窗口读取失败 {urlsplit(url).hostname} ({type(exc).__name__})"
        ) from None


def write_raster(path, arrays, crs, transform, nodata, names):
    with rio.open(
        path,
        "w",
        driver="GTiff",
        height=arrays.shape[1],
        width=arrays.shape[2],
        count=len(names),
        dtype=arrays.dtype,
        crs=crs,
        transform=transform,
        nodata=nodata,
        compress="deflate",
        photometric="RGB" if len(names) == 3 else "MINISBLACK",
    ) as ds:
        ds.write(arrays)
        ds.descriptions = names
    with rio.open(path) as ds:
        valid = int(np.count_nonzero(ds.dataset_mask()))
        check(valid > 0 and ds.count == len(names), "空窗口")
        bbox = list(transform_bounds(ds.crs, "EPSG:4326", *ds.bounds))
        return {
            "sha256": digest(path),
            "file": path.name,
            "size": path.stat().st_size,
            "bands": list(names),
            "crs": str(crs),
            "transform": list(transform)[:6],
            "shape": [ds.height, ds.width],
            "resolution_m": ds.res[0],
            "bbox": bbox,
            "valid_pixels": valid,
        }


def optical(client, day, hashes, target, private):
    meta = read(DATA / "chips" / f"{day}.json")
    (rec,) = [
        x
        for x in meta["records"]
        if x["chip_row"] == CHIP.row_off and x["chip_col"] == CHIP.col_off
    ]
    folder = PLATFORM / "data/safe" / rec["product_uri"]
    item_id = f"S2C_11SLT_{day.replace('-', '')}_0_L2A"
    href = S2_STAC + item_id
    item = fetch(client, href)
    check(
        item["id"] == item_id
        and item["properties"]["s2:product_uri"] == folder.name
        and folder.name == meta["report"]["product"],
        "SCL 产品身份不匹配",
    )
    rasters, originals = [], []
    for band in S2_BANDS:
        (file,) = folder.glob(f"GRANULE/*/IMG_DATA/R10m/*_{band}_10m.jp2")
        key = file.relative_to(PLATFORM / "data/safe").as_posix()
        check(file.resolve() == file and digest(file) == hashes[key], f"SAFE 来源校验失败 {band}")
        originals.append({"band": band, "filename": file.name, "sha256": hashes[key]})
        with rio.open(file, driver="JP2OpenJPEG") as ds:
            if not rasters:
                crs, transform, bounds = ds.crs, ds.window_transform(CHIP), ds.window_bounds(CHIP)
            check(
                ds.crs == crs and ds.window_transform(CHIP) == transform and ds.res == (10, 10),
                "RGB 波段网格不一致",
            )
            rasters.append(ds.read(1, window=CHIP))
    rgb = np.stack(rasters)
    check(rgb.shape == (3, 128, 128) and rgb.dtype == np.uint16, "波段形状异常")
    scl_url = item["assets"]["scl"]["href"]
    check(
        scl_url
        == (
            "https://sentinel-cogs.s3.us-west-2.amazonaws.com/"
            "sentinel-s2-l2a-cogs/11/S/LT/2026/10/" + item_id + "/SCL.tif"
        ),
        "SCL 端点不匹配",
    )
    scl, sc, tr, win = raster_window(scl_url, bounds, crs)
    check(
        sc == crs and scl.shape == (64, 64) and tr.almost_equals(transform * rio.Affine.scale(2)),
        "SCL 与光学影像未对齐",
    )
    classes = scl.filled(0)
    check(int(classes.max()) <= 11, "异常 SCL 类别")
    counts = {str(k): int(v) for k, v in zip(*np.unique(classes, return_counts=True))}
    valid = np.repeat(np.repeat(np.isin(classes, (4, 5, 6)), 2, 0), 2, 1)
    valid &= (rgb > 0).all(0) & (rgb < 65535).all(0)
    rgb[:, ~valid] = 0
    name = "s2-" + day.replace("-", "") + "-r6272-c8320"
    write_raster(private / f"{name}-scl.tif", classes[None], sc, tr, 0, ("SCL",))
    data = write_raster(target / f"{name}.tif", rgb, crs, transform, 0, S2_BANDS)
    print(name, data["shape"], data["valid_pixels"], "SCL", counts, flush=True)
    return (
        dict(
            id=name,
            asset="rgb-10m",
            modality="eo",
            sensor="sentinel-2",
            product="S2_L2A",
            acquired_at=rec["sensing_time"],
            source=folder.name,
            stac=href,
            input_bands=originals,
            window={"row": 6272, "column": 8320, "height": 128, "width": 128},
            scl_url=scl_url,
            scl_window=win,
            scl_counts=counts,
            valid_classes=[4, 5, 6],
            **data,
        ),
        bounds,
        crs,
    )


def radar(client, bounds, crs, target):
    item = fetch(client, S1_STAC)
    check(item["id"] == RTC and item["collection"] == "sentinel-1-rtc", "RTC 来源不符")
    asset = item["assets"]["vv"]
    url = asset["href"]
    check(
        url.startswith("https://sentinel1euwestrtc.blob.core.windows.net/sentinel1-grd-rtc/")
        and "?" not in url
        and asset["raster:bands"][0]["spatial_resolution"] == 10,
        "RTC 端点或分辨率不符",
    )
    token = fetch(client, "https://planetarycomputer.microsoft.com/api/sas/v1/token/sentinel-1-rtc")
    vv, rc, tr, win = raster_window(url + "?" + token["token"].lstrip("?"), bounds, crs)
    check(
        vv.dtype == np.float32 and abs(tr.a - 10) < 0.01 and abs(tr.e + 10) < 0.01, "RTC 网格不匹配"
    )
    values = vv.filled(-32768)
    values[~np.isfinite(values)] = -32768
    name = "s1-20261014-1352-vv"
    data = write_raster(target / f"{name}.tif", values[None], rc, tr, -32768, ("VV",))
    print(name, data["shape"], data["valid_pixels"], data["crs"], flush=True)
    return dict(
        id=name,
        asset="vv-10m",
        modality="sar",
        sensor="sentinel-1",
        product="S1_RTC",
        acquired_at=item["properties"]["datetime"],
        source=RTC,
        stac=S1_STAC,
        window=win,
        source_bbox=item["bbox"],
        upstream_checksum=asset.get("file:checksum"),
        **data,
    )


def gauge(client, folder):
    doc = fetch(client, GAUGE)
    forecast = fetch(client, PREDICTIONS)
    check(doc["metadata"]["id"] == "9410660" and len(doc["data"]) == 31 * 24, "潮位站数据不完整")
    start = datetime(2026, 9, 14, tzinfo=timezone.utc)
    for i, x in enumerate(doc["data"]):
        check(
            x["t"] == (start + timedelta(hours=i)).strftime("%Y-%m-%d %H:%M")
            and math.isfinite(float(x["v"])),
            "潮位时间序列不连续或缺测",
        )
    save(folder / "noaa-hourly.json", doc)
    for x, y in zip(doc["data"], forecast["predictions"], strict=True):
        check(x["t"] == y["t"] and math.isfinite(float(y["v"])), "预报缺失或时间口径不一致")
    save(folder / "noaa-predictions.json", forecast)
    print("NOAA", doc["metadata"]["id"], len(doc["data"]), flush=True)


def prepare():
    os.umask(0o077)
    if LOCK.exists() and (INPUTS / "records.json").exists():
        verify_source_files()
        print("已核对本机缓存，无需再次下载")
        return
    if os.environ.get("CPU_OFFLINE") == "1":
        raise ValueError("Offline preparation requires existing example inputs")
    (DATA / "media").mkdir(exist_ok=True, parents=True)
    check(not INPUTS.exists() and not MEDIA.exists(), "已有数据目录，请先核对现有数据")
    hashes = dict(
        line.split("  ", 1)[::-1]
        for line in (PLATFORM / "data/SAFE.sha256").read_text().splitlines()
    )
    with (
        TemporaryDirectory(prefix=".incoming-", dir=DATA) as tmp,
        httpx.Client(timeout=45, trust_env=False, follow_redirects=False) as client,
    ):
        private, target = Path(tmp) / "snapshots", Path(tmp) / "media"
        private.mkdir()
        target.mkdir()
        with rio.Env(GDAL_NUM_THREADS="2", OPJ_NUM_THREADS="2", PROJ_NETWORK="OFF"):
            a, box, crs = optical(client, DAY_A, hashes, target, private)
            b, box_b, crs_b = optical(client, DAY_B, hashes, target, private)
            check(box == box_b and crs == crs_b, "两期范围不一致")
            radar_data = radar(client, box, crs, target)
        gauge(client, private)
        save(
            private / "records.json",
            {"collection": COLLECTION, "records": [a, b, radar_data], "gauge": GAUGE},
        )
        manifest = {
            "revision": REV,
            "files": {
                (dest / p.name).relative_to(DATA).as_posix(): digest(p)
                for src, dest in ((target, MEDIA), (private, INPUTS))
                for p in sorted(src.iterdir())
            },
        }
        if LOCK.exists():
            check(read(LOCK) == manifest, "远程资产或本机来源已改变，未覆盖数据")
        else:
            save(LOCK, manifest)
        target.rename(MEDIA)
        private.rename(INPUTS)
        verify_source_files()
        print("公开数据已校验并固定在本机")


if __name__ == "__main__":
    argparse.ArgumentParser(description=__doc__).parse_args()
    prepare()
