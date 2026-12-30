"""Shared API and MCP tool schemas. Only local ids, version pins and bounded operations."""

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from geoext.earth import task
from geoext.lab import check

from . import KEY, MODELS, OPS, SID, dataset
from .quality import QUALITY, assess


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Collection(Input):
    dataset: str = Field(pattern="^" + KEY + "$")
    version: str | None = Field(default=None, pattern="^[a-f0-9]{64}$")


class Filters(Collection):
    split: str | None = Field(default=None, max_length=20)
    label: str | None = Field(default=None, max_length=96)
    region: str | None = Field(default=None, max_length=96)
    scene: str | None = Field(default=None, max_length=180)
    sample_id: str | None = Field(default=None, pattern="^" + SID + "$")
    labeled: bool | None = None
    min_cloud: float | None = Field(None, ge=0, le=100)
    max_cloud: float | None = Field(None, ge=0, le=100)
    max_shadow: float | None = Field(None, ge=0, le=100)
    min_clear: float | None = Field(None, ge=0, le=100)
    min_valid: float | None = Field(None, ge=0, le=100)
    min_radar: float | None = Field(None, ge=0, le=100)
    max_clipped: float | None = Field(None, ge=0, le=100)
    min_sharpness: float | None = Field(None, ge=0)


class Quality(Filters):
    model: Literal["optical", "radar", "visual"]
    limit: int = Field(12, ge=1, le=48)


class Search(Filters):
    order_by: Literal["optical", "radar", "visual"] | None = None
    offset: int = Field(default=0, ge=0, le=10000000)
    limit: int = Field(default=12, ge=1, le=48)


class Profile(Collection):
    # These are the only two current adapters that write a same-site time series.
    dataset: Literal["pastis", "cloudsen"]
    target: str = Field(min_length=1, max_length=64)
    sensor: Literal["all", "S2", "S1A", "S1D"] = "all"
    start: str | None = Field(None, pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    end: str | None = Field(None, pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
    min_clear: float | None = Field(None, ge=0, le=100)
    offset: int = Field(0, ge=0, le=10000)
    limit: int = Field(8, ge=0, le=96)


class Screen(Collection):
    model: Literal["dinov3", "remoteclip"]


class Rank(Screen):
    target: str = Field(min_length=1, max_length=64)
    k: int = Field(default=5, ge=1, le=10)


class Water(Collection):
    model: Literal["ndwi", "vv"]
    target: str = Field(min_length=1, max_length=64)


class Segment(Collection):
    model: Literal["sam", "sam3"]
    target: str = Field(min_length=1, max_length=64)
    prompt: str = Field(min_length=1, max_length=80)


SCHEMAS = {
    "sample_catalog": Input,
    "sample_profile": Profile,
    QUALITY: Quality,
    "sample_search": Search,
    "sample_rank": Rank,
    "sample_screen": Screen,
    "sample_segment": Segment,
    "sample_water": Water,
}


def resolve(op, args):
    key = args["dataset"]
    d = dataset(key, args.get("version"))
    model = args["model"]
    check(model in d["capabilities"].get(op, []), "该数据集不支持所选操作或模型")
    if op == QUALITY:
        return dict(
            site=d["title"],
            version=d["version"],
            dataset=key,
            operation=op,
            days=[],
            parents=[],
            **assess(d, args),
        )
    rows = d["rows"]
    ids = {r["sample_id"]: r for r in rows}
    target = args.get("target", "all")
    parents = []
    if target.startswith("ep_"):
        uid, _, rank = target.partition(":")
        p = task(uid)
        check(
            p["kind"] == "benchmark" and p["status"] == "succeeded",
            "需要成功的基准任务",
        )
        e = p["earth"]
        check(e["version"] == d["version"] and e["dataset"] == key, "上游样本或版本不匹配")
        parents.append(uid)
        selected = e["selection"]
        if rank:
            check(rank.isdecimal() and 1 <= int(rank) <= len(selected), "样本排名超出范围")
            selected = [selected[int(rank) - 1]]
    elif target == "validation":
        check(op == "sample_rank", "验证查询仅适用检索")
        selected = [i for i, r in ids.items() if r["split"] == "val"]
        check(any(r["split"] == "train" for r in rows), "缺少独立图库")
    elif target == "all":
        check(op != "sample_rank", "请用单个样本或 validation")
        selected = [i for i, r in ids.items() if r["split"] != "test"]
    elif target.startswith("region:"):
        selected = [
            i for i, r in ids.items() if r.get("region") == target[7:] and r["split"] != "test"
        ]
    else:
        selected = [target]
    check(selected and all(i in ids for i in selected), "目标不存在或未选中任何样本")
    # Only small, quality-screened chips get the larger segmentation budget.
    segment_limit = (
        48
        if parents
        and e["operation"] == QUALITY
        and all(ids[i]["width"] * ids[i]["height"] <= 512 * 512 for i in selected)
        else 12
    )
    check(
        len(selected) <= (segment_limit if op == "sample_segment" else 100),
        "单次样本过多，请缩小范围",
    )
    if op == "sample_rank":
        check(len(selected) == 1 or target == "validation", "请指定上游的一项排名")
        train = [i for i, r in ids.items() if r["split"] == "train"]
        gallery = train or [i for i, r in ids.items() if r["split"] != "test"]
        check(all(set(gallery) - {s} for s in selected), "图库中没有其他样本")
    if op == "sample_segment":
        prompt = args["prompt"]
        if prompt == "upstream_box":
            check(
                parents and e["operation"] in ("sample_segment", "sample_water"),
                "需要上游非空预测掩膜",
            )
            check(
                all(any(f["id"] == s and f["pixels"] for f in e["frames"]) for s in selected),
                "指定样本有空掩膜",
            )
        elif re.fullmatch(r"[0-9]{1,5}(,[0-9]{1,5}){3}", prompt):
            x, y, u, v = map(int, prompt.split(","))
            check(
                len(selected) == 1
                and 0 <= x < u <= ids[selected[0]]["width"]
                and 0 <= y < v <= ids[selected[0]]["height"],
                "像素框越界或位置不唯一",
            )
        else:
            check(
                model == "sam3" and re.fullmatch(r"[A-Za-z][A-Za-z -]{0,79}", prompt),
                "需要 SAM 3 英文概念或有效像素框",
            )
    return {
        "site": d["title"],
        "version": d["version"],
        "dataset": key,
        "operation": op,
        "days": [],
        "parents": parents,
        "samples": selected,
    }


def description(op, args):
    return MODELS[args["model"]] + " · " + OPS[op]
