"""Shared input validation for HTTP and MCP. All joins are server-side by immutable IDs."""

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import DAYS, RUN, TARGET, proposals, sites, task


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    target: str = Field(pattern=rf"^({TARGET}|{RUN}(:[1-9][0-9]?)?)$", max_length=40)


class Segment(Input):
    prompt: str = Field(min_length=1, max_length=100)
    dates: list[Annotated[str, Field(max_length=10)]] = Field(
        default_factory=lambda: list(DAYS), min_length=1, max_length=5
    )

    @field_validator("dates")
    @classmethod
    def validate_days(cls, value):
        if not set(value) <= set(DAYS) or len(set(value)) != len(value):
            raise ValueError("只接受本机五个观测日期，不得重复")
        return sorted(value)


class Find(Input):
    date: str = Field(max_length=10)
    scope: Literal["other_sites", "same_site", "all"] = "other_sites"
    k: int = Field(default=5, ge=1, le=12)

    @field_validator("date")
    @classmethod
    def validate_date(cls, value):
        if value not in DAYS:
            raise ValueError("无该日期")
        return value


class Composite(Input):
    region: str = Field(default="full", max_length=40)


class Earth(Composite):
    mode: Literal["per_date", "joint", "nano"] = "per_date"


SCHEMAS = {
    "sam": Segment,
    "sam3": Segment,
    "dinov3": Find,
    "tessera": Composite,
    "olmoearth": Earth,
}


def coords(value):
    if not re.fullmatch(r"\d{1,3},\d{1,3},\d{1,3},\d{1,3}", value):
        raise ValueError("请使用切片内的像素框 x1,y1,x2,y2")
    a, b, c, d = map(int, value.split(","))
    if not (0 <= a < c <= 128 and 0 <= b < d <= 128):
        raise ValueError("像素框超出切片")
    return [a, b, c, d]


def resolve(name, args):
    parents = []

    def prior(uid):
        source = task(uid)
        if source["status"] != "succeeded":
            raise ValueError("上游结果尚未成功")
        if uid not in parents:
            parents.append(uid)
        return source

    target = args["target"]
    if target.startswith("ep_"):
        uid, _, rank = target.partition(":")
        source = prior(uid)
        target = source["earth"]["site"]
        if rank:
            hits = source["earth"]["frames"]
            if source["kind"] != "dinov3" or int(rank) > len(hits):
                raise ValueError("相似结果排名超出范围")
            target = hits[int(rank) - 1]["site"]
    if target not in sites():
        raise ValueError("未登记的窗口，请使用已核实的切片行列")
    days = args.get("dates", list(DAYS))
    prompt = args.get("prompt", args.get("region", "full"))
    res = {"site": target, "days": days, "parents": parents}
    if name == "dinov3":
        return res
    if prompt.startswith("ep_"):
        row = prior(prompt)
        if row["kind"] not in ("sam", "sam3") or row["earth"]["site"] != target:
            raise ValueError("掩膜必须来自同位置的 SAM 任务")
        available = {f["date"] for f in row["earth"]["frames"] if f["pixels"]}
        if not available or (name in ("sam", "sam3") and not set(days) <= available):
            raise ValueError("所选日期没有非空掩膜，不能推测目标位置")
        res["mask"] = prompt
    elif prompt == "island_box":
        boxes = proposals(target)
        if not set(days) <= boxes.keys():
            raise ValueError(
                "该窗口无唯一且稳定的岛状候选框，可提供像素框或使用 SAM 3 英文概念提示"
            )
        res["boxes"] = {d: boxes[d] for d in days}
    elif prompt == "full" and name in ("olmoearth", "tessera"):
        pass
    elif (
        name == "sam3" and re.fullmatch(r"[A-Za-z][A-Za-z0-9 -]{0,99}", prompt) and prompt != "full"
    ):
        res["text"] = prompt
    else:
        box = coords(prompt)
        res["boxes"] = {d: box for d in days}
    return res
