"""Rebuild the four missing public example files and verify their published SHA-256.

Generate deterministic synthetic rasters in memory and compare with the upstream references.
No paths, TIFF headers, or serialized bytes are supplied by the user or by the LLM.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np
from rasterio.io import MemoryFile
from rasterio.transform import from_origin

from . import check, digest


def strip_zlib(raw, pixels):
    """Encode the single image strip with zlib 6, independent of GDAL's deflater.

    GDAL builds using libdeflate produce a different stream for the modified gradient.
    Only operate on the classic little-endian single-strip image we just created.
    """
    check(raw[:4] == b"II*\x00", "非预期 TIFF 格式")
    (offset,) = struct.unpack_from("<I", raw, 4)
    (n,) = struct.unpack_from("<H", raw, offset)
    tags = {}
    for i in range(n):
        pos = offset + 2 + 12 * i
        key, kind, count, value = struct.unpack_from("<HHII", raw, pos)
        tags[key] = (kind, count, value, pos + 8)
    check(tags[273][:2] == (4, 1) and tags[279][:2] == (4, 1), "需要单条带的合成 TIFF")
    start = tags[273][2]
    size, field = tags[279][2:]
    check(
        start + size == len(raw)
        and field + 4 < start
        and zlib.decompress(raw[start:]) == pixels.tobytes(),
        "条带布局或样本与合成数据不一致",
    )
    block = zlib.compress(pixels.tobytes(), level=6)
    return raw[:field] + struct.pack("<I", len(block)) + raw[field + 4 : start] + block


def encode(data):
    with MemoryFile() as mem:
        with mem.open(
            driver="GTiff",
            width=data.shape[1],
            height=data.shape[0],
            count=1,
            dtype=data.dtype,
            nodata=0,
            crs="EPSG:6933",
            compress="deflate",
            zlevel=6,
            transform=from_origin(0, data.shape[0], 1, 1),
        ) as ds:
            ds.write(data, 1)
        content = strip_zlib(mem.read(), data)
    with MemoryFile(content) as check_file, check_file.open() as src:
        check(
            src.crs.to_epsg() == 6933 and src.nodata == 0 and np.array_equal(src.read(1), data),
            "重新编码后像素或地理参考发生变化",
        )
    return content


def reconstruct():
    before = (np.indices((16, 16)).sum(0) + 1).astype("<u2")
    after = before.copy()
    after[4:12, 4:12] += 500
    a = np.ones((10, 10), dtype="uint8")
    b = a.copy()
    b[:, -2:] = 0
    return {
        f"{name}.tif": encode(data)
        for name, data in (
            ("change-before", before),
            ("change-after", after),
            ("overlap-a", a),
            ("overlap-b", b),
        )
    }


def expected():
    from .measure import CHANGE, SEARCH, examples

    _, payload, reference, _ = examples(CHANGE)
    masks = examples(SEARCH)[-1]["data"]["rasters"]
    return {
        **{payload[k]["file"]: reference["data"][k]["sha256"] for k in ("before", "after")},
        **{r["file"]: r["sha256"] for r in masks},
    }


def verified(name, checksum):
    check(Path(name).name == name and name.endswith(".tif"), "异常示例文件名")
    raw = reconstruct()[name]
    check(digest(raw) == checksum, f"{name} 与官方 SHA-256 不一致")
    return raw


def stage_fixture(folder, name, checksum):
    content = verified(name, checksum)
    with (folder / name).open("xb") as f:
        f.write(content)


def main():
    refs = expected()
    data = reconstruct()
    check(
        set(data) == set(refs) and all(digest(b) == refs[k] for k, b in data.items()),
        "合成影像与文档摘要不匹配，保留原状",
    )
    print("Verified four synthetic fixtures")


if __name__ == "__main__":
    main()
