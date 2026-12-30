"""Offline Web Mercator context and pixel-level verification of every RGB thumbnail."""

import json
import os

import numpy as np
import rasterio
from PIL import Image
from pyproj import Transformer
from rasterio.transform import array_bounds
from rasterio.warp import Resampling, calculate_default_transform, reproject
from rasterio.windows import Window

from .earth import DAYS
from .previews import inventory
from .scene import sha
from .settings import BASE, DATA, PLATFORM, save

OUT = DATA / "basemap"


def prepare():
    os.umask(0o077)
    OUT.mkdir(exist_ok=True)
    count = 0
    maps = []
    previews = inventory()
    with rasterio.Env(GDAL_NUM_THREADS="2", GDAL_CACHEMAX=256 * 1024**2):
        for day in DAYS:
            info = json.loads((DATA / "chips" / (day + ".json")).read_text())
            safe = PLATFORM / "data/safe" / info["report"]["product"]
            window = Window(7000, 5504, 3904, 3008)
            channels = []
            for band in ("B04", "B03", "B02"):
                (file,) = safe.glob(f"GRANULE/*/IMG_DATA/R10m/*_{band}_10m.jp2")
                with rasterio.open(file, driver="JP2OpenJPEG") as scene:
                    if scene.crs.to_epsg() != 32611:
                        raise ValueError("Unexpected Sentinel-2 CRS")
                    transform = scene.window_transform(window)
                    source = scene.crs
                    dn = scene.read(1, window=window)
                    # Independently reproduce the tour's color stretch from a wider read.
                    level = np.clip((dn.astype(np.float32) - 1000) / 2500, 0.0, 1.0)
                    channels.append((np.power(level, 0.6) * 255).astype(np.uint8))
            rgb = np.stack(channels, axis=-1)
            for row in info["records"]:
                r, c = row["chip_row"], row["chip_col"]
                x, y = c - window.col_off, r - window.row_off
                p = previews[(day, f"r{r}_c{c}_s128.webp")]
                with Image.open(p) as image:
                    np.testing.assert_array_equal(
                        rgb[y : y + 128, x : x + 128, :], np.asarray(image)
                    )
                count += 1
            h, w = rgb.shape[:2]
            merc, mw, mh = calculate_default_transform(
                source, "EPSG:3857", w, h, *array_bounds(h, w, transform), resolution=16
            )
            out = np.zeros((4, mh, mw), dtype=np.uint8)
            for i, arr in enumerate([*channels, np.full((h, w), 255, dtype=np.uint8)]):
                reproject(
                    arr,
                    out[i],
                    src_transform=transform,
                    src_crs=source,
                    dst_transform=merc,
                    dst_crs="EPSG:3857",
                    resampling=Resampling.bilinear,
                    num_threads=2,
                )
            west, south, east, north = Transformer.from_crs(
                3857, 4326, always_xy=True
            ).transform_bounds(*array_bounds(mh, mw, merc))
            path = OUT / (day + ".webp")
            Image.fromarray(out.transpose(1, 2, 0)).save(path, format="WEBP", quality=91, method=4)
            maps.append(
                dict(
                    day=day,
                    west=west,
                    south=south,
                    east=east,
                    north=north,
                    width=mw,
                    height=mh,
                    sha256=sha(path),
                    file=path.name,
                )
            )
            print(
                day, count, "thumbnails pixel-identical", path.stat().st_size, "bytes", flush=True
            )
    if count != 910 or len({(m["west"], m["south"], m["north"], m["east"]) for m in maps}) != 1:
        raise ValueError("Incomplete RGB check or grid mismatch")
    save(
        BASE / "artifacts/basemap.json",
        dict(maps=maps, crs="EPSG:3857", verified=count, max_pixel_error=0),
    )


if __name__ == "__main__":
    prepare()
