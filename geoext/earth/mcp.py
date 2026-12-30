"""Local Earth packs and sample registry on stdio. No path, URL or shell tools."""

import asyncio
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from geoext.samples import LABELS as SAMPLE_LABELS
from geoext.samples.contracts import SCHEMAS as SAMPLE_SCHEMAS
from geoext.settings import EARTH_API as API
from geoext.settings import UI

from . import PREFIX, RUN
from .catalog import LABELS, URIS, metadata, skill
from .contracts import SCHEMAS

app = Server("geonemo-earth")
client = build_opener(ProxyHandler({}))
SAMPLE_HELP = {
    "sample_profile": "仅限 pastis 和 cloudsen，同址时序摘要。查询既有作业及其样本和上游关系用 earth_result。target 为样本编号或上游任务号:名次。pastis 有 S2 晴空 NDVI 与 S1A 升轨、S1D 降轨 VV/VH，cloudsen 有专家云量和 OCM 云 IoU。sensor 默认 all，start/end 为 YYYY-MM-DD，min_clear 只筛 S2。limit=0 仅统计，最多 96 条/传感器。",
    "sample_catalog": "列出版本、划分、类别、地区和支持的操作。完整说明见 skill://geonemo-samples/SKILL.md。",
    "sample_quality": "按光学可见地表 optical、雷达有效率 radar 或 RGB 曝光 visual 排序，质量阈值用百分数，最多 48 张。earth_result 获取 selection，后续 target 用任务号。详见 skill://geonemo-quality/SKILL.md。",
    "sample_search": "对已登记的样本取条件交集，质量阈值用百分数，未知值不通过，order_by 可用 optical、radar、visual。offset 从 0 起。使用目录中的版本和筛选值。",
    "sample_rank": "以样本 ID 或上游任务号:名次检索相似图，validation 对训练集作验证。用 earth_result 查询。",
    "sample_screen": "逐场景留一筛选成对候选片，黄框为人工参考。用 earth_result 查询。",
    "sample_water": "用 NDWI 或 VV 提取水体，target 用样本 ID、region:地区、all 或上游任务引用。用 earth_result 查询。",
    "sample_segment": "对样本或上游选择集分割。prompt 用英文概念（仅 sam3）、x1,y1,x2,y2 或 upstream_box。用 earth_result 查询。",
}


@app.list_resources()
async def resources():
    return [
        types.Resource(uri=uri, name="geonemo-" + name, mimeType="text/markdown")
        for name, uri in URIS.items()
    ]


@app.read_resource()
async def resource(uri):
    key = next(k for k, v in URIS.items() if v == str(uri))
    return skill(key)


@app.list_tools()
async def tools():
    return [
        types.Tool(
            name=t["name"],
            description=t["label"] + "。" + SAMPLE_HELP[t["name"]]
            if t["name"] in SAMPLE_HELP
            else t["label"]
            + (
                "。提交任务后用 earth_result 查询。"
                + t["skill"].split("description: ")[1].splitlines()[0]
                if "skill" in t
                else ""
            ),
            inputSchema=t["inputSchema"],
        )
        for t in metadata()
    ]


def transport(path, args=None):
    headers = {
        "X-GeoNemo-Project-ID": "default",
        "Content-Type": "application/json",
        "X-Earth-Client": os.environ.get("EARTH_CLIENT", "pack")
        if os.environ.get("EARTH_CLIENT") in {"qwen", "pi"}
        else "pack",
    }
    if os.environ.get("EARTH_BATCH"):
        headers["X-Earth-Batch"] = os.environ["EARTH_BATCH"]
    req = Request(API + PREFIX + path, None if args is None else json.dumps(args).encode(), headers)
    with client.open(req, timeout=15) as reply:
        return json.load(reply)


def compact(row):
    uid = row["id"]
    data = row["earth"]
    frames = [
        {
            k: f[k]
            for k in (
                "date",
                "site",
                "mean",
                "joint",
                "valid",
                "region_cells",
                "pixels",
                "area_m2",
                "instances",
                "cosine",
                "box",
            )
            if k in f
        }
        for f in data["frames"]
    ]
    for f in frames:
        if f.get("joint"):
            f["date"] = "joint"
    result = {
        "verified": True,
        "run_id": uid,
        "pack": row["kind"],
        "model": row["model"],
        "status": row["status"],
        "phase": row["phase"],
        "target": data["site"],
        "args": data["args"],
        "parents": data["parents"],
        "dates": data["days"],
        "task_url": UI + "/tasks?run=" + uid,
        "frames": frames,
    }
    if row["status"] == "succeeded":
        result.update(
            elapsed=row["elapsed"],
            files={
                k: API + PREFIX + "/runs/" + uid + "/files/" + k
                for k in data["files"]
                if not k.endswith(".png")
            },
        )
        for k in ("shape", "ref_date", "metric", "nonempty", "gallery"):
            if k in data:
                result[k] = data[k]
    elif row["status"] == "failed":
        result["error"] = row["error"]
    if row["kind"] == "benchmark":
        result.update(
            {
                k: data[k]
                for k in ("dataset", "operation", "version", "selection", "stats", "samples")
                if k in data
            }
        )
        result["frames"] = [
            {
                k: v
                for k, v in frame.items()
                if k not in ("source", "layer", "sar", "truth", "qa", "predicted_boxes", "scores")
            }
            for frame in data["frames"]
        ]
    return result


def rpc(name, args):
    try:
        if name in SAMPLE_LABELS:
            params = SAMPLE_SCHEMAS[name].model_validate(args).model_dump(exclude_none=True)
            if name == "sample_catalog":
                return {"verified": True, **transport("/datasets")}
            if name == "sample_profile":
                return {"verified": True, **transport("/samples/profile", params)}
            if name == "sample_search":
                data = transport("/samples/search", params)
                for row in data["items"]:
                    row["preview"] = (
                        API + PREFIX + "/previews/" + data["version"] + "/" + row["sample_id"]
                    )
                return {"verified": True, **data}
            return compact(transport("/" + name + "/runs", params))
        if name == "earth_sites":
            return dict(verified=True, **transport("/sites"))
        if name == "earth_result":
            uid = args["run_id"]
            if not re.fullmatch(RUN, uid):
                raise ValueError("Invalid id")
            return compact(transport("/runs/" + uid))
        kind = name.removeprefix("earth_")
        args = SCHEMAS[kind].model_validate(args).model_dump()
        return compact(transport("/" + kind + "/runs", args))
    except HTTPError as exc:
        try:
            why = json.load(exc).get("detail")
        except ValueError:
            why = None
        return {
            "verified": False,
            "error": why
            if exc.code == 422 and isinstance(why, str)
            else "GeoNeMo HTTP " + str(exc.code),
        }
    except (OSError, ValueError, KeyError):
        return {"verified": False, "error": "请核对参数与本机 GeoNeMo 服务状态"}


@app.call_tool()
async def call(name, arguments):
    if name not in LABELS:
        raise ValueError("Unknown earth tool")
    result = await asyncio.to_thread(rpc, name, arguments)
    return result


async def main():
    async with stdio_server() as streams:
        await app.run(*streams, app.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(main())
