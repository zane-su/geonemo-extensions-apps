"""MCP adapter for the local Pi runtime. One model-selected operation per call."""

import asyncio
import hashlib
import json
import os
import re
import threading
import time
from urllib.request import ProxyHandler, build_opener
from uuid import uuid4

from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from geoext.earth import mcp as earth
from geoext.settings import UI

from . import ACTIONS, EARTH, LOCAL, SEA, SKILLS, SUBMIT
from . import maritime as sea
from . import tools as local
from .permissions import LOOKUPS, restricted

app = Server("geonemo-pi")
HELP = {
    "earth_sites": "列出五期 Sentinel-2 位置、日期和分辨率。按内容找图用 scene_search。",
    "earth_result": "读取 ep_ 任务的状态、证据和上游引用，等待已提交的作业，不能启动新任务。",
    "earth_sam": "SAM 2.1 五期或按 dates 分割。target 为 r行号_c列号 或上游任务号。prompt 三选一：仅填 island_box（自动逐期光谱候选框）、仅填 x1,y1,x2,y2 或仅填上游掩膜任务号。不能拼接，不能传文本概念。",
    "earth_sam3": "SAM 3 按指定英文概念或框分割。prompt 为英文、像素框或 island_box。target 用位置或检索任务号:排名。省略 dates 则五期，命中单期须指定 dates。",
    "earth_dinov3": "DINOv3 检索。target 为 r行号_c列号，date 是参考日期，scope=same_site 仅比较同址其余日期。下游取命中目标用返回的任务号:排名，并传命中日期。",
    "earth_tessera": "TESSERA v2 Nano 五期联合像元特征图。target 位置或上游任务号，region 可为 full、像素框或 SAM 任务号，按掩膜并集统计。",
    "earth_olmoearth": "OlmoEarth 1.3 多光谱特征。mode=per_date 逐期，joint 联合，nano 为 1.2。target 位置或任务号，region 用 SAM 任务号可绑定掩膜。",
    "sample_quality": "生成影像质量图和可复用选集。model=optical 按可见地表降序，radar 按雷达有效率，visual 按 RGB 非纯黑白率。低云默认 max_cloud=5,min_clear=90。limit 最多48，条件取交集。下游用任务号。",
    "sample_profile": "仅限 pastis 和 cloudsen 的同址多时相序列统计。查询任务输入和父任务使用 earth_result 或 task_list。",
    "sample_catalog": "查询基准样本库，列出各集合版本、数量、类别、地区、划分、波段和支持的模型。基准任务以此为准。",
    "sample_search": "只读检索基准样本，百分比过滤，labeled 有效标注，order_by 可按质量排序。total 为匹配总数。",
    "sample_water": "水体提取。model=ndwi 用绿光和近红外，vv 用 SAR。target=样本ID、上游选集任务号、region:地区、all。仅有标注时报告 IoU。",
    "sample_segment": "样本分割。target=样本ID、上游任务号或任务号:排名。prompt=英文概念(仅sam3)、像素框或 upstream_box（预测掩膜包围框）。禁止用真值作提示。",
    "sample_screen": "按源场景留一筛选小目标候选，输出选集，未预测船框。",
    "sample_rank": "以图搜图。target=单个样本、上游任务号:排名 或 validation（验证集查询训练集）。k 为近邻数。",
}
CANCEL = "vessel_detection_cancel"
RENDER = "vessel_detection_render_report"
GATE = None
# A Maritime gateway owns one blocking portal and a mutable collection of
# verified references. Pi can dispatch several tools in a single model step.
MARITIME_LOCK = threading.Lock()
IN_FLIGHT = {}
CACHE = {}
BATCH = os.environ.get("EARTH_BATCH") or "eg_" + uuid4().hex
os.environ["EARTH_BATCH"] = BATCH
os.environ["EARTH_CLIENT"] = "pi"


def schema(s):
    if isinstance(s, list):
        return [schema(x) for x in s]
    if not isinstance(s, dict):
        return s
    d = {
        k: schema(v)
        for k, v in s.items()
        if k not in ("title", "default") or (k == "default" and v is not None)
    }
    if "anyOf" in d and len(d["anyOf"]) == 2 and {"type": "null"} in d["anyOf"]:
        opts = d.pop("anyOf")
        d.update(next(v for v in opts if v != {"type": "null"}))
    if "enum" in d and "type" not in d:
        d["type"] = "string"
    return d


def spec(name, help, fields):
    return types.Tool(
        name=name,
        description=help,
        inputSchema={**schema(fields), "additionalProperties": False},
    )


@app.list_tools()
async def tools():
    result = []
    for t in [*await earth.tools(), *await local.app.list_tools()]:
        desc = HELP.get(t.name, t.description)
        if t.name in SUBMIT:
            desc += " 计算并等待此项，返回任务号和结果。"
        tool = spec(t.name, desc, t.inputSchema)
        fields = tool.inputSchema["properties"]
        if t.name in {"sample_quality", "sample_search"}:
            fields["label"]["description"] = (
                "仅限目录 facets.label 内的精确类别值，没有类别筛选时省略。此参数不是任务标题。"
            )
            fields["split"]["description"] = "验证集填 val。sample_quality 不选 test。"
            fields["sample_id"]["description"] = (
                "可选，精确限制样本编号。已知编号时不必再写其他无关条件。"
            )
        if t.name == "sample_quality":
            fields["limit"].pop("default", None)
            fields["limit"]["description"] = "入选张数。单个填 1，未指定填 12，最多 48。"
            tool.inputSchema["required"].append("limit")
        if "target" in fields and t.name.startswith("sample_"):
            fields["target"]["description"] = (
                "选集内单张用 ref（完整任务号:排名），整批用任务号，独立查询可用样本编号。"
            )
        result.append(tool)
    for name in SEA:
        if name in (CANCEL, RENDER):
            result.append(
                spec(
                    name,
                    "仅按用户明确请求取消指定的 Pi 检测。"
                    if name == CANCEL
                    else "按任务号读取官方渲染报告的状态。叠图使用 show_vessels。",
                    sea.spec({"run_id": sea.RUN}, "run_id"),
                )
            )
        else:
            result.append(spec(name, sea.DESCRIPTIONS[name], sea.PARAMS[name]))
    result.append(
        spec(
            "read_skill",
            "加载已登记的 GeoNeMo Skill，传名称 geonemo-*。Maritime 光学用 s2、雷达用 s1、影像目录用 discovery。",
            sea.spec(
                {"skill": {"type": "string", "enum": sorted([*SKILLS, *sea.SKILLS])}},
                "skill",
            ),
        )
    )
    result.append(
        spec(
            "task_list",
            "列出本地任务中心最近任务和上游引用，可筛选来源、类型或状态。",
            sea.spec(
                {
                    "kind": {"type": "string"},
                    "source": {"type": "string"},
                    "status": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 50},
                }
            ),
        )
    )
    assert set(ACTIONS) == {t.name for t in result}
    if restricted():
        return [t for t in result if t.name in LOOKUPS]
    return result


@app.list_resources()
async def resources():
    return [
        types.Resource(uri=f"skill://{name}/SKILL.md", name=name, mimeType="text/markdown")
        for name in SKILLS
    ]


@app.read_resource()
async def resource(uri):
    name = next(k for k in SKILLS if str(uri) == f"skill://{k}/SKILL.md")
    return SKILLS[name].read_text()


def gateway():
    global GATE
    if GATE is None:
        context = json.loads(os.environ.get("PI_GEO_CONTEXT") or "{}")
        GATE = sea.Gateway(
            [
                {"role": "assistant", "content": context.get("refs", "")},
                {"role": "user", "content": context.get("question", "")},
            ]
        )
    return GATE


def maritime(name, args):
    with MARITIME_LOCK:
        return maritime_operation(name, args)


def explicit_rerun(question):
    if re.search(
        r"不要|无需|禁止|不必|不准|不提交|不启动|不重|别再|仅查|只查|只读|dry.run|do not|don't|no rerun",
        question,
        re.IGNORECASE,
    ):
        return False
    return bool(
        re.search(
            r"重跑|重算|重新.{0,12}(执行|跑|计算|检测|推理|提交)|新建.{0,8}(检测|任务)|从头检测|再跑|rerun|recompute|from scratch",
            question,
            re.IGNORECASE,
        )
    )


def maritime_operation(name, args):
    g = gateway()
    if name in (CANCEL, RENDER):
        run = args["run_id"]
        if run not in g.states:
            raise ValueError("请先查验指定任务状态。")
        if name == CANCEL:
            ticket = sea.read(sea.RUNS / run / "ticket.json")
            if (
                run not in g.question
                or not re.search("取消|停止|cancel", g.question, re.IGNORECASE)
                or not ticket.get("key", "").startswith("pi-maritime-")
                or ticket.get("run_id") != run
            ):
                raise ValueError("只能根据用户明确提供的 Pi 任务号取消检测。")
            return dict(verified=True, **g.state(g.rpc(name, run_id=run), run))
        report = g.rpc(name, run_id=run)
        if report.get("run_id") != run or not re.fullmatch(
            "[0-9a-f]{64}", report.get("manifest_sha256", "")
        ):
            raise ValueError("报告与任务不匹配")
        rid = g.runs[run]
        links = {}
        for prefix in ("", "live/"):
            rel = f"{prefix}{rid}/{run}/report/report.html"
            try:
                if sea.checked_file(rel):
                    links["report"] = "/maritime/" + rel
                    break
            except (OSError, ValueError, KeyError):
                continue
        return {
            "verified": True,
            "run_id": run,
            "record_id": rid,
            "links": links,
            "sha256": report["manifest_sha256"],
            "cached": report["cached"],
            "resources": [
                {"name": item["name"], "sha256": item["sha256"]} for item in report["resources"]
            ],
        }
    if name == sea.STATUS and args.get("wait"):
        end = time.monotonic() + 1200
        while True:
            r = g.execute(name, args)
            if r.get("status") not in {"queued", "running", "pending"} or time.monotonic() >= end:
                return r
            time.sleep(3)
    if name in (sea.S1, sea.S2):
        # Require both a dedicated start tool call and a positive rerun request
        # before bypassing a previously registered detector job.
        g.fresh = explicit_rerun(g.question)
    return g.execute(name, args)


def skill(key):
    aliases = sea.SKILLS
    name = aliases.get(key, key.removeprefix("skill://").removesuffix("/SKILL.md"))
    if not name.startswith("geonemo-"):
        name = "geonemo-" + name
    if name not in SKILLS:
        return {"verified": False, "error": "技能名称无效", "available": list(SKILLS)}
    if name in aliases.values():
        return maritime(sea.READ, {"skill": next(k for k, v in aliases.items() if v == name)})
    data = SKILLS[name].read_bytes()
    return {
        "verified": True,
        "name": name,
        "uri": f"skill://{name}/SKILL.md",
        "sha256": hashlib.sha256(data).hexdigest(),
        "instructions": data.decode(),
    }


def history(limit=10, **filters):
    with build_opener(ProxyHandler({})).open(UI + "/tasks/feed", timeout=35) as f:
        rows = json.load(f)["tasks"]
    rows = [t for t in rows if all(t.get(k) == v for k, v in filters.items())]
    return {
        "verified": True,
        "total": len(rows),
        "tasks": [
            {
                **{
                    k: t.get(k)
                    for k in (
                        "id",
                        "kind",
                        "source",
                        "model",
                        "created",
                        "status",
                        "observation",
                        "batch",
                    )
                },
                "parents": (t.get("earth") or {}).get("parents", []),
                **(
                    {
                        "dataset": (t.get("earth") or {}).get("dataset"),
                        "sample_ids": t.get("inputs", [])[:12],
                        "input_count": len(t.get("inputs", [])),
                    }
                    if t.get("kind") == "benchmark"
                    else {}
                ),
            }
            for t in rows[:limit]
        ],
    }


def run(name, args):
    identity = json.dumps([name, args], sort_keys=True)
    if name in SUBMIT and identity in CACHE:
        return {**CACHE[identity], "reused_in_turn": True}
    if name.startswith("sample_") and args.get("target"):
        refs = [
            r["ref"]
            for previous in CACHE.values()
            for r in previous.get("references", [])
            if previous.get("dataset") == args.get("dataset") and r["sample_id"] == args["target"]
        ]
        if refs:
            return {
                "verified": False,
                "error": "该样本已入选，请以完整 ref 为 target，保留上游关系。可选 "
                + "、".join(refs),
            }
    result = earth.rpc(name, args)
    if name in SUBMIT or name == "earth_result":
        end = time.monotonic() + 1250
        while result.get("status") in {"running", "queued"} and time.monotonic() < end:
            uid = result["run_id"]
            time.sleep(0.45)
            value = earth.rpc("earth_result", {"run_id": uid})
            if not value.get("verified"):
                result["warning"] = "状态暂不可用，请按任务号复查"
                break
            result = value
        if result.get("status") == "succeeded" and result.get("selection"):
            result["references"] = [
                {"sample_id": sid, "ref": f"{result['run_id']}:{index}"}
                for index, sid in enumerate(result["selection"], 1)
            ]
        if name in SUBMIT and result.get("run_id"):
            result["submitted"] = True
            result["batch"] = BATCH
            CACHE[identity] = result
    return result


def compact(data):
    value = {
        k: v
        for k, v in data.items()
        if k not in {"task_url", "files", "mcp_calls", "visual_review"}
    }
    if data.get("mcp_calls"):
        # Pi can forward text only. Preserve provenance without forwarding RPC arguments.
        value["mcp_calls"] = [
            {k: step[k] for k in ("tool", "count", "ok", "sha256") if k in step}
            for step in data["mcp_calls"]
        ]
    if value.get("display") == "scene_gallery":

        def center(item):
            lat, lon = item.get("lat"), item.get("lon")
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                text = f"{abs(lat):.5f}°{'N' if lat >= 0 else 'S'}, {abs(lon):.5f}°{'E' if lon >= 0 else 'W'}"
                return {**item, "chip_center": text}
            return item

        value["groups"] = [
            {**group, "items": [center(item) for item in group["items"]]}
            for group in data.get("groups", [])
        ]
    if "items" in value and value.get("dataset"):
        value["items"] = [
            {
                k: v
                for k, v in item.items()
                if k not in {"preview", "bounds", "transform", "crs", "series_file"}
            }
            for item in value["items"]
        ]
    if "frames" in value and len(value["frames"]) > 12:
        value["frames"] = [
            {
                k: v
                for k, v in item.items()
                if k
                in {
                    "id",
                    "date",
                    "area_m2",
                    "pixels",
                    "iou",
                    "instances",
                    "score",
                    "cloud_pct",
                    "clear_pct",
                }
            }
            for item in value["frames"]
        ]
    if "datasets" in value:
        value["datasets"] = [
            {k: v for k, v in item.items() if k not in {"schema", "model_notes"}}
            for item in value["datasets"]
        ]
    return value


@app.call_tool()
async def call(name, arguments):
    try:
        if restricted() and name not in LOOKUPS:
            data = {
                "verified": False,
                "error": "本轮只读，仅能查询已有数据和结果，不能新建、取消或修改作业。",
            }
        elif name in EARTH:
            # Only identical submissions are serialized. Independent tools remain parallel.
            if name in SUBMIT:
                key = json.dumps([name, arguments], sort_keys=True)
                async with IN_FLIGHT.setdefault(key, asyncio.Lock()):
                    data = await asyncio.to_thread(run, name, arguments)
            else:
                data = await asyncio.to_thread(run, name, arguments)
        elif name in LOCAL:
            result = await local.app.call_tool(name, arguments)
            content = result[0] if isinstance(result, tuple) else result
            data = json.loads(content[0].text)
            data.setdefault("verified", "error" not in data)
        elif name in SEA:
            data = await asyncio.to_thread(maritime, name, arguments)
        elif name == "read_skill":
            data = await asyncio.to_thread(skill, arguments["skill"])
        elif name == "task_list":
            data = await asyncio.to_thread(history, **arguments)
        else:
            raise ValueError("未知工具")
    except Exception as exc:  # noqa: BLE001 - redact private service details at the MCP boundary
        data = {
            "verified": False,
            "error": f"{name} 无法完成，请核对输入、权限和服务状态 ({type(exc).__name__})",
        }
        if isinstance(exc, ValueError) and name in (CANCEL, RENDER):
            data["error"] = str(exc)[:150]
    # Pi displays the full structured evidence; the model sees a smaller observation.
    return types.CallToolResult(
        content=[
            types.TextContent(
                type="text",
                text=json.dumps(compact(data), ensure_ascii=False, separators=(",", ":")),
            )
        ],
        structuredContent=data,
        isError=not data.get("verified") or data.get("status") == "failed",
    )


async def main():
    try:
        async with stdio_server() as streams:
            await app.run(*streams, app.create_initialization_options())
    finally:
        import sys

        vision = sys.modules.get("geoext.scene.vision")
        if vision is not None:
            await vision.worker.close()
        if GATE is not None:
            GATE.close()


if __name__ == "__main__":
    asyncio.run(main())
