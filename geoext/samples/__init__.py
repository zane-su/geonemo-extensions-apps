"""Versioned, local sample registry. Only registered identifiers cross the API."""

import re
from functools import lru_cache

from geoext.lab import BASE, check, read, sha

from .quality import candidates

STORE = BASE / "registry"
CURRENT = STORE / "active.json"
KEY = r"[a-z][a-z0-9-]{1,30}"
SID = rf"{KEY}_[0-9]{{3,7}}"
EMBED = ("dinov3", "remoteclip")
MODELS = {
    "optical": "光学可见地表",
    "radar": "SAR 有效覆盖",
    "visual": "RGB 曝光",
    "dinov3": "DINOv3 SAT",
    "remoteclip": "RemoteCLIP",
    "sam": "SAM 2.1",
    "sam3": "SAM 3",
    "ndwi": "NDWI > 0",
    "vv": "SAR VV < −17 dB",
}
OPS = {
    "sample_quality": "影像质量筛选",
    "sample_rank": "影像检索",
    "sample_screen": "小目标筛选",
    "sample_segment": "目标分割",
    "sample_water": "水体提取",
}
LABELS = {
    "sample_profile": "基准库 · 多时相统计",
    "sample_catalog": "基准库 · 发现数据集",
    "sample_search": "基准库 · 筛选样本",
    **{k: "基准库 · " + v for k, v in OPS.items()},
}


def base(key, version):
    check(
        bool(re.fullmatch(KEY, key) and re.fullmatch("[a-f0-9]{64}", version)),
        "未知数据版本",
    )
    folder = STORE / key / version
    check(folder.resolve() == folder, "目录不允许链接")
    return folder


def active():
    return read(CURRENT) if CURRENT.is_file() else {}


@lru_cache(maxsize=24)
def snapshot(key, version):
    file = base(key, version) / "manifest.json"
    check(
        file.is_file() and not file.is_symlink() and sha(file) == version,
        "样本清单校验失败",
    )
    doc = read(file)
    check(doc["dataset"] == key, "数据集与版本不匹配")
    return dict(doc, version=version)


def dataset(key, version=None):
    version = version or active().get(key)
    check(bool(version), "未登记的数据集")
    return snapshot(key, version)


def asset(doc, name):
    digest = doc["files"].get(name)
    check(
        digest and re.fullmatch(r"[a-z0-9_-]+\.(png|npy|npz)|series_[0-9]+\.json", name),
        "未登记的样本文件",
    )
    path = base(doc["dataset"], doc["version"]) / name
    check(path.is_file() and not path.is_symlink() and sha(path) == digest, "样本校验失败")
    return path


def summary(doc):
    return {
        k: v
        for k, v in doc.items()
        if k not in ("rows", "files", "encoders", "origin", "quality_method")
    }


def index():
    return [summary(dataset(k, v)) for k, v in sorted(active().items())]


def query(doc, filters):
    items, _ = candidates(doc, filters)
    offset = filters.get("offset", 0)
    rows = items[offset : offset + filters.get("limit", 12)]
    return {
        "dataset": doc["dataset"],
        "version": doc["version"],
        "total": len(items),
        "offset": offset,
        "items": rows,
        "capabilities": doc["capabilities"],
    }
