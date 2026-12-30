"""Use the live GeoNeMo contract and verify every advertised artifact before spatial filtering."""

import hashlib
import json
from dataclasses import dataclass

import numpy as np

from .. import live
from ..settings import BASE, DATASET, ROOT
from . import ARCH, ART, CACHE, CONTRACT, CORPUS, DIM, name_at, read, records, sha


def require(condition, why):
    if not condition:
        raise live.QueryError(why)


def digest(x):
    return hashlib.sha256(
        json.dumps(x, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def tile_key(r):
    return r["sensing_time"][:10], r["chip_row"], r["chip_col"]


def image_key(key):
    d, r, c = key
    return f"{d}/{name_at(r, c)}"


@dataclass
class Index:
    release: dict
    corpus: dict
    entries: dict
    features: dict
    vectors: np.ndarray

    @property
    def days(self):
        return sorted({x[0] for x in self.entries})

    def describe(self, key):
        day, row, col = key
        doc = self.entries[key]
        loc = doc["locator"]
        return dict(
            date=day,
            chip=f"r{row} c{col}",
            lat=loc["center_lat"],
            lon=loc["center_lon"],
            ref=f"retrieval://{DATASET}/" + doc["artifact_id"],
            product=loc["product_name"],
            utc=loc["sensing_time"],
            gsd=loc["gsd"],
            size=loc["chip_size"],
        )

    def summary(self):
        lat = [e["locator"]["center_lat"] for e in self.entries.values()]
        lon = [e["locator"]["center_lon"] for e in self.entries.values()]
        return dict(
            dataset=DATASET,
            local_index=CORPUS,
            dates=self.days,
            locations=len({k[1:] for k in self.entries}),
            total=len(self.entries),
            center_bounds=[min(lon), min(lat), max(lon), max(lat)],
            region="美国加州洛杉矶港、长滩及邻近海面",
            source="GeoNeMo MCP 切片目录 · RemoteCLIP 本地余弦排序",
            manifest_id=self.corpus["manifest_id"],
            profile_id=self.release["profile_id"],
            space_id=self.release["space_id"],
            resolution_m=10,
            chip_size=128,
        )

    def search(self, vector):
        query = np.asarray(vector, dtype=np.float32)
        require(
            query.shape == (DIM,)
            and np.isfinite(query).all()
            and abs(np.linalg.norm(query) - 1) < 1e-4,
            "文本向量未归一化或维度错误。",
        )
        keys = list(self.entries)
        scores = self.vectors @ query
        order = np.argsort(-scores, kind="stable")
        return [(keys[i], float(scores[i]), rank) for rank, i in enumerate(order, 1)], dict(
            retrieved=len(keys),
            inventory=len(keys),
            exact=True,
            score_metric="cosine",
            ranking_source="numpy_remoteclip",
            inventory_source=DATASET,
        )


async def load_index(call):
    corpus = next(
        (d for d in (await call("retrieval_list_corpora"))["items"] if d["id"] == DATASET), None
    )
    require(corpus and corpus["counts"]["searchable_vectors"] == 910, "GeoNeMo 的五景索引未就绪。")
    online = {}
    async for page in live.pages(call, "retrieval_list_artifacts", corpus_id=DATASET, limit=100):
        for doc in page:
            k = tile_key(doc["locator"])
            require(k not in online, "在线影像索引中含有重复位置。")
            online[k] = doc
    require(
        len(online) == 910 and len({doc["artifact_id"] for doc in online.values()}) == 910,
        "在线切片不完整。",
    )
    for file in (ART / f"{ARCH}.json", ART / "evidence.json", CACHE / f"{ARCH}.npy"):
        require(
            file.resolve() == file and file.is_file(),
            "请先运行 appctl.py stage 和 scene 生成图文索引。",
        )
    reg = {"profile_id": CORPUS, "space_id": "remoteclip-rgb-" + digest(CONTRACT)[:16]}
    meta = read(ART / f"{ARCH}.json")
    rows = records()
    path = CACHE / f"{ARCH}.npy"
    require(
        meta["encoder"] == CONTRACT
        and meta["rows"] == [r["chip_id"] for r in rows]
        and sha(path) == meta["sha256"]
        and not path.is_symlink()
        and meta["preview_manifest"] == sha(BASE / "artifacts/preview-sha256.json"),
        "RGB 预览或向量校验失败。",
    )
    v = np.load(path, allow_pickle=False)
    require(v.shape == (910, DIM) and v.dtype == np.float32, "影像向量无效。")
    require(
        np.isfinite(v).all() and np.max(abs(np.linalg.norm(v, axis=1) - 1)) < 1e-4,
        "影像向量归一化有误。",
    )
    entries = {}
    for row in rows:
        k = tile_key(row)
        require(k in online and k not in entries, "日期与切片坐标未能一一对应。")
        loc = online[k]["locator"]
        require(
            row["product_uri"] == loc["product_name"]
            and all(row[attr] == loc[attr] for attr in ("sensing_time", "chip_size", "gsd"))
            and all(abs(row[attr] - loc[attr]) < 1e-7 for attr in ("center_lon", "center_lat")),
            "本地 RGB 与官方检索坐标不一致。",
        )
        entries[k] = online[k]
    aux = read(ART / "evidence.json")
    require(
        aux["algorithm_sha256"] == sha(ROOT / "geoext/scene/features.py")
        and aux["raster_sha256"] == sha(BASE / "artifacts/raster.json")
        and set(aux["scenes"]) == {image_key(x) for x in entries},
        "多光谱辅助证据与当前影像不同步。",
    )
    return Index(reg, corpus, entries, {k: aux["scenes"][image_key(k)] for k in entries}, v)
