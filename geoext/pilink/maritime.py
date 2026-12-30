"""Typed Maritime operations over the scoped GeoNeMo stdio MCP service."""

import json
import math
import re
import sys
import time
from contextlib import ExitStack, asynccontextmanager
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

import jsonschema
from anyio.from_thread import start_blocking_portal
from mcp import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from geoext.maritime import BASE, COLLECTION, PACK
from geoext.maritime.profile import stdio_config
from geoext.scene.discovery import when
from geoext.settings import SRC, save

from .maritime_files import (
    HOME,
    PREVIEWS,
    RID,
    RUNS,
    UUID,
    checked_file,
    digest,
    folder,
    port_box,
    read,
    reference,
)

SKILLS = {
    "discovery": "geonemo-imagery-discovery",
    "s1": "geonemo-sentinel-1-vessel-detection",
    "s2": "geonemo-sentinel-2-vessel-detection",
}
READ = "read_skill"
LIST, SEARCH, EXACT = "catalog_list_collections", "catalog_search", "catalog_get_record"
S1, S2 = (f"sentinel_{n}_vessel_detection_start" for n in (1, 2))
STATUS, RESULT = "vessel_detection_get_status", "vessel_detection_get_result"
PREVIEW, VIEW = "show_imagery", "show_vessels"
CONTEXT_MARKER = "\nMaritime 已展示引用（使用前须重新查证）\n"
UPSTREAM = {
    LIST,
    SEARCH,
    EXACT,
    S1,
    S2,
    STATUS,
    RESULT,
    "vessel_detection_cancel",
    "vessel_detection_render_report",
}
LABELS = {
    READ: "GeoNeMo · 读取官方 Skill",
    LIST: "Maritime · 可用集合",
    SEARCH: "Maritime · 检索产品",
    EXACT: "Maritime · 核对来源",
    PREVIEW: "Maritime · 影像预览",
    S1: "Maritime · 启动 SAR 检测",
    S2: "Maritime · 启动光学检测",
    STATUS: "Maritime · 查询任务",
    RESULT: "Maritime · 读取候选",
    VIEW: "Maritime · 叠图与报告",
}
DESCRIPTIONS = {
    READ: "按传感器加载官方技能和合同。discovery 查目录，s1 雷达 SAR，s2 光学。相同技能读一次。",
    LIST: "查看 Maritime 可访问集合。集合由宿主固定为 maritime-amd，无参数。",
    SEARCH: "按日期和传感器查完整 SAFE 景。sensor 选 all、s1 或 s2。日期 YYYY-MM-DD，单日 start_date 和 end_date 相同，范围含首尾。不限定就省略。place 仅填用户点名的地名。filename 只填完整 SAFE 文件名。bbox 是 [西,南,东,北]。",
    EXACT: "精读所选单景的产品来源及已登记的任务编号。用实际 record_id。没有任务时才需启动。",
    PREVIEW: "在聊天里展示无标记影像。record_ids 是选中的一景或多景，scope 为 full 整景或 port 港区。",
    S1: "对已核实的单景雷达 GRD 启动真实 CPU 检测。显式重算才创建新任务，不能用于查看已有任务。",
    S2: "对已核实的单景光学 L2A 启动真实 CPU 检测。显式重算才创建新任务，不能用于查看已有任务。",
    STATUS: "用登记的 run_id 精读状态。只查进度时 wait=false。要求完成检测、取结果或绘图时 wait=true，可挂起到结束。",
    RESULT: "从成功的 run_id 读取全量 MCP 分页并筛选、导出。scope 选 port 港区、full 整景或 bbox 指定框。min_score 为含等号的下限，默认 0。top_k 是只保留最高分前 K 个，不限则省略。candidate_id 只用于点名某个候选。无需为了换阈值重跑。",
    VIEW: "把已筛选的 selection 叠在对应影像上，生成交互图及可点击的官方本地报告。用户要图、展示检测、查阅报告时用。只计数或导出无需调用。",
}
TEXT = {"type": "string", "minLength": 1, "maxLength": 160}
BBOX = {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}
RECORD = {"type": "string", "pattern": "^" + RID + "$"}
RUN = {"type": "string", "pattern": "^" + UUID + "$"}


def spec(properties, *required):
    return {"type": "object", "properties": properties, "required": list(required)}


PARAMS = {
    READ: spec({"skill": {"enum": list(SKILLS)}}, "skill"),
    LIST: spec({}),
    SEARCH: spec(
        {
            "sensor": {"enum": ["all", "s1", "s2"]},
            "start_date": TEXT,
            "end_date": TEXT,
            "place": TEXT,
            "bbox": BBOX,
            "filename": TEXT,
        },
        "sensor",
    ),
    PREVIEW: spec(
        {
            "record_ids": {
                "type": "array",
                "items": RECORD,
                "minItems": 1,
                "maxItems": 12,
            },
            "scope": {"enum": ["full", "port"]},
        },
        "record_ids",
        "scope",
    ),
    **{name: spec({"record_id": RECORD}, "record_id") for name in [EXACT, S1, S2]},
    STATUS: spec({"run_id": RUN, "wait": {"type": "boolean"}}, "run_id", "wait"),
    RESULT: spec(
        {
            "run_id": RUN,
            "scope": {"enum": ["port", "full", "bbox", "chip"]},
            "chip": {"type": "string", "pattern": r"^r[0-9]{1,5} c[0-9]{1,5}$"},
            "min_score": {"type": "number", "minimum": 0, "maximum": 1},
            "strict_min": {"type": "boolean"},
            "top_k": {"type": "integer", "minimum": 1, "maximum": 10000},
            "bbox": BBOX,
            "candidate_id": {"type": "string", "pattern": "^candidate-[0-9]{6}$"},
        },
        "run_id",
        "scope",
    ),
    VIEW: spec({"selection": {"type": "string", "pattern": "^q[0-9]{1,2}$"}}, "selection"),
}


class Denied(ValueError):
    """Safe, actionable observation. A recoverable invalid proposal goes back to the caller."""


def require(condition, message):
    if not condition:
        raise Denied(message)


def valid_box(box):
    require(
        len(box) == 4
        and all(math.isfinite(v) for v in box)
        and -180 <= box[0] < box[2] <= 180
        and -90 <= box[1] < box[3] <= 90,
        "请使用有效的西、南、东、北四个坐标。",
    )
    return box


def stated_boxes(messages):
    """Accept literal WGS84 coordinates only. A place name is never an invented rectangle."""
    num = r"(-?\d{1,3}(?:\.\d+)?)"
    pattern = re.compile(r"(?<![\d.])" + r"\s*[,，、\s]\s*".join([num] * 4) + r"(?![\d.])")
    for message in reversed(messages):
        if message.get("role") != "user":
            continue
        boxes = []
        for match in pattern.findall(message["content"]):
            try:
                boxes.append(valid_box(list(map(float, match))))
            except Denied:
                pass
        if boxes:
            return boxes
    return []


def source_day(item):
    stamp = item.get("acquired_at") or item["metadata"]["acquired_start"]
    return datetime.fromisoformat(stamp).astimezone(UTC).date().isoformat()


def brief(item):
    meta = item["metadata"]
    return {
        "record_id": item["id"],
        "date": source_day(item),
        "sensor": meta["sensor"],
        "platform": meta["platform"],
        "product": meta["product:type"],
    }


def excerpt(text, key):
    """Use the actual, checksum-verified Skill paragraphs as model input, without vendor evals."""
    parts = text.split("\n\n")
    if key == "discovery":
        return "\n".join(
            x
            for x in parts
            if x.startswith(("Use the host", "1. Establish", "## Workflow"))
            or "Follow `has_more`" in x
        ).split("\n3. ")[0]
    return "\n".join(
        x
        for x in parts
        if x.startswith(("Use the sensor", "For a single", "1. Resolve", "The service resolves"))
    ).split("\n6. ")[0]


@asynccontextmanager
async def connect():
    cfg = StdioServerParameters(**stdio_config())
    with (folder(HOME) / "mcp.log").open("a") as log:
        async with (
            stdio_client(cfg, errlog=log) as pipes,
            ClientSession(*pipes) as session,
        ):
            await session.initialize()
            yield session


class Gateway:
    def __init__(self, messages, fresh=False):
        self.stack = ExitStack()
        self.question = messages[-1]["content"]
        self.boxes = stated_boxes(messages)
        self.fresh = fresh
        self.skills = {}
        self.items = {}
        self.records = {}
        self.runs = {}
        self.states = {}
        self.pages = {}
        self.queries = {}
        self.started = {}
        self.trace = []
        self.listed = False
        self.nonce = uuid4().hex
        self.portal = None
        self.history_ids = set()
        self.grids = {}
        self.positions = {}
        self.chips = {}
        for row, col in re.findall(r"(?i)r(\d{1,5})[ _，,]*c(\d{1,5})(?!\d)", self.question):
            self.link_chip(None, f"r{row} c{col}")
        for message in messages[-7:]:
            self.history_ids.update(
                re.findall(r"(?<![\da-z])" + RID + r"(?![\da-z])", message["content"])
            )
            for run in re.findall(r"(?<![\da-z])" + UUID + r"(?![\da-z])", message["content"]):
                self.runs[run] = None
            if message.get("role") == "assistant" and CONTEXT_MARKER in message["content"]:
                try:
                    refs = json.loads(message["content"].rsplit(CONTEXT_MARKER, 1)[-1])
                except (ValueError, RecursionError):
                    continue
                jobs = refs.get("任务") if isinstance(refs, dict) else None
                for job in jobs[:34] if isinstance(jobs, list) else []:
                    if not isinstance(job, dict) or job.get("scope") != "chip":
                        continue
                    rid = str(job.get("record_id", ""))
                    grid = str(job.get("chip", ""))
                    if (
                        re.fullmatch(RID, rid)
                        and rid.startswith("s2-")
                        and re.fullmatch(r"r\d{1,5} c\d{1,5}", grid)
                    ):
                        self.link_chip(f"{rid[3:7]}-{rid[7:9]}-{rid[9:]}", grid)
        # References are untrusted. They only enable an exact read, never authorize a job.
        self.explicit_runs = set(self.runs)

    def link_chip(self, day, name):
        from geoext.scene import records

        if not self.grids:
            self.grids = {
                (r["sensing_time"][:10], f"r{r['chip_row']} c{r['chip_col']}"): r for r in records()
            }
        for (date, grid), rec in self.grids.items():
            if name == grid and (day is None or day == date):
                self.chips[date, grid] = rec

    def selected_chips(self, rows):
        for group in rows:
            for row in group["items"]:
                self.link_chip(row["date"], row["chip"])

    def close(self):
        self.stack.close()

    def open(self):
        if self.portal is None:
            self.portal = self.stack.enter_context(start_blocking_portal())
            self.client = self.stack.enter_context(
                self.portal.wrap_async_context_manager(connect())
            )
            self.tools = {
                x.name: x.inputSchema for x in self.portal.call(self.client.list_tools).tools
            }
            require(UPSTREAM <= self.tools.keys(), "官方 Maritime MCP 缺少所需接口。")
            self.resources = {
                str(x.uri) for x in self.portal.call(self.client.list_resources).resources
            }

    def rpc(self, name, **args):
        require(name in UPSTREAM, "未开放该接口。")
        jsonschema.validate(args, {**self.tools[name], "additionalProperties": False})
        mark = time.monotonic()
        reply = self.portal.call(self.client.call_tool, name, args)
        safe = {k: v for k, v in args.items() if k not in {"idempotency_key", "cursor"}}
        self.trace.append(
            {
                "tool": name,
                "args": safe,
                "ms": round(1000 * (time.monotonic() - mark), 1),
                "ok": not reply.isError,
            }
        )
        require(
            not reply.isError and isinstance(reply.structuredContent, dict),
            f"GeoNeMo 接口 {name} 未成功，不能据此推断零匹配。",
        )
        data = reply.structuredContent
        if "items" in data or "detections" in data:
            self.trace[-1].update(
                count=len(data.get("items", data.get("detections", []))),
                more=data.get("next_cursor") is not None,
            )
        return data

    def execute(self, name, args):
        self.trace = []
        try:
            self.open()
            if "bbox" in args:
                require(
                    args["bbox"] in self.boxes,
                    "未提供此坐标框，请保留地名或要求准确的范围。",
                )
            target = {
                READ: self.skill,
                LIST: self.collections,
                SEARCH: self.search,
                EXACT: self.exact,
                PREVIEW: self.preview,
                STATUS: self.status,
                RESULT: self.result,
                VIEW: self.report,
            }
            if name in (S1, S2):
                value = self.start(name, **args)
            else:
                value = target[name](**args)
            return dict(**value, verified=True, mcp_calls=self.trace)
        except Denied as e:
            return {"error": str(e), "verified": False, "mcp_calls": self.trace}
        except Exception as e:  # noqa: BLE001 - redact private service details at the MCP boundary
            print(
                "Maritime action failed",
                name,
                type(e).__name__,
                flush=True,
                file=sys.stderr,
            )
            return {
                "error": f"{name} 校验或服务连接失败（{type(e).__name__}），请勿使用历史数据补齐。",
                "verified": False,
                "mcp_calls": self.trace,
            }

    def skill(self, skill):
        name = SKILLS[skill]
        base = (SRC / "skills/skills" if skill == "discovery" else PACK / "skills") / name
        files = [
            "SKILL.md",
            "references/tool-contracts.md",
            "references/geometry-semantics.md"
            if skill == "discovery"
            else "references/media-retrieval.md",
        ]
        uri = f"skill://{name}/"
        require(uri + "SKILL.md" in self.resources, "MCP 未公布该技能。")
        data = {}
        for filename in files:
            mark = time.monotonic()
            (item,) = self.portal.call(self.client.read_resource, uri + filename).contents
            checksum = sha256(item.text.encode()).hexdigest()
            require(
                str(item.uri) == uri + filename and checksum == digest(base / filename),
                "官方 Skill 与本地锁定的版本不符。",
            )
            data[filename] = item.text
            self.trace.append(
                {
                    "tool": "resources/read",
                    "uri": str(item.uri),
                    "sha256": checksum,
                    "ms": round(1000 * (time.monotonic() - mark), 1),
                }
            )
        content = excerpt(data["SKILL.md"], skill)
        require(
            "catalog_" in content and (skill == "discovery" or "get_result" in content),
            "Skill 工作说明不完整。",
        )
        self.skills[skill] = content
        return {
            "skill": skill,
            "name": name,
            "uri": uri + "SKILL.md",
            "instructions": content,
        }

    def collections(self):
        data = self.rpc(LIST)
        require(
            [c["name"] for c in data["items"]] == [COLLECTION] and not data.get("next_after"),
            "MCP 集合范围已变更。",
        )
        self.listed = True
        return {"collections": data["items"]}

    def search(
        self,
        sensor,
        start_date=None,
        end_date=None,
        place=None,
        bbox=None,
        filename=None,
    ):
        args = {"collection": COLLECTION, "limit": 20}
        if start_date:
            args["when_from"] = when(start_date)
        if end_date:
            args["when_to"] = when(end_date, True)
        require(
            not start_date or not end_date or start_date <= end_date,
            "开始日期应早于或等于结束日期。",
        )
        filters = {}
        if sensor != "all":
            filters["sensor"] = "Sentinel-" + sensor[1]
        if filename:
            filters["filename"] = filename
        if filters:
            args["filters"] = filters
        if bbox:
            args["bbox"] = valid_box(bbox)
        if place:
            value = re.sub(r"[\s·，、/—\-–]+", "", place.casefold())
            known = {
                "洛杉矶",
                "洛杉矶港",
                "洛杉矶港区",
                "长滩",
                "长滩港",
                "长滩港区",
                "洛杉矶长滩",
                "洛杉矶长滩港",
                "洛杉矶长滩港区",
                "洛杉矶港长滩港",
                "losangeles",
                "losangelesport",
                "longbeach",
                "longbeachport",
                "港区",
                "港口",
                "la",
                "la港",
                "洛杉矶港和长滩港",
                "洛杉矶和长滩",
                "losangeleslongbeach",
                "洛杉矶港及长滩港",
                "洛杉矶港口",
            }
            if value in known:
                args.setdefault("bbox", port_box())
            else:
                require(not filename, "查找准确产品名时请单独核实地点。")
                args["text"] = place
        rows = {}
        cursor = None
        seen = set()
        total = None
        warnings = []
        while True:
            res = self.rpc(SEARCH, **args, **({"cursor": cursor} if cursor is not None else {}))
            require(
                not res.get("partial")
                and not res.get("truncated")
                and (total is None or total == res["total"]),
                "目录分页不完整。",
            )
            total = res["total"]
            warnings.extend(res.get("warnings") or [])
            for hit in res["items"]:
                rid = hit["id"]
                require(
                    re.fullmatch(RID, rid)
                    and rid not in rows
                    and hit["collection"] == COLLECTION
                    and all(hit["metadata"].get(k) == v for k, v in filters.items())
                    and (not start_date or source_day(hit) >= start_date)
                    and (not end_date or source_day(hit) <= end_date),
                    "目录产品超出请求范围。",
                )
                rows[rid] = hit
            cursor = res.get("next_cursor")
            if cursor is None:
                break
            require(cursor not in seen and len(seen) < 20, "目录游标异常。")
            seen.add(cursor)
        require(len(rows) == total, "目录总数和完整分页不符。")
        self.items.update(rows)
        products = sorted(map(brief, rows.values()), key=lambda r: r["date"])
        groups = {}
        for row in products:
            key = (row["sensor"], row["product"])
            groups.setdefault(key, []).append(row["record_id"])
        return {
            "collection": COLLECTION,
            "filters": args,
            "count": total,
            "complete": True,
            "warnings": warnings,
            "items": products,
            "series": [
                {"sensor": s, "product": p, "count": len(ids), "record_ids": ids}
                for (s, p), ids in groups.items()
            ]
            if len(groups) > 1
            else [],
            "location_basis": "本地洛杉矶与长滩港区，其他地名只按目录文字匹配"
            if place
            else "目录元数据",
        }

    def exact(self, record_id):
        rid = record_id
        require(
            re.fullmatch(RID, rid)
            and rid in self.items.keys() | self.history_ids | set(self.runs.values()),
            "先检索或指定准确 record_id，不能猜测。",
        )
        rec = self.rpc(EXACT, collection=COLLECTION, record_id=rid)
        meta = rec["metadata"]
        inv = read(BASE / "inventory" / (rid + ".json"))["metadata"]
        require(
            rec["id"] == rid
            and rec["collection"] == COLLECTION
            and meta["sensor"] == "Sentinel-" + rid[1]
            and meta["platform"].startswith(rid[:2].upper())
            and meta["product:type"] == ("GRD" if rid.startswith("s1") else "S2MSI2A")
            and source_day(rec).replace("-", "") == rid[3:]
            and all(meta[k] == inv[k] for k in ("filename", "source_checksum", "sensor"))
            and (
                rid not in self.items or self.items[rid]["metadata"]["filename"] == meta["filename"]
            ),
            "目录、传感器或源产品指纹不一致，已停止。",
        )
        self.records[rid] = rec
        self.items[rid] = rec
        known = (
            reference(rid)["run_id"]
            if (BASE / "evidence" / rid / "current.json").is_file()
            else None
        )
        if known:
            self.runs[known] = rid
        return dict(
            **brief(rec),
            collection=COLLECTION,
            filename=meta["filename"],
            source_checksum=meta["source_checksum"],
            registered_run=known,
            known_status="须通过 MCP 查验" if known else None,
        )

    def preview(self, record_ids, scope):
        require(
            len(record_ids) == len(set(record_ids)) and all(r in self.items for r in record_ids),
            "只能展示当前目录确认的产品。",
        )
        rows = []
        for rid in record_ids:
            item = self.items[rid]
            meta = read(PREVIEWS / rid / "public.json")
            file = f"previews/{rid}/{scope}.webp"
            require(
                meta["source"]["tree_sha256"] == item["metadata"]["source_checksum"]
                and meta["source"]["record_id"] == rid
                and checked_file(file),
                "预览图与源产品不符。",
            )
            rows.append(dict(**brief(item), image="/maritime/" + file, grid=meta["grid"]))
        return {
            "display": "maritime_imagery",
            "scope": scope,
            "items": rows,
            "bbox": port_box() if scope == "port" else None,
        }

    def start(self, tool, record_id):
        rid = record_id
        require(
            rid in self.records
            and rid[:2] in self.skills
            and tool == (S1 if rid.startswith("s1") else S2),
            "必须读取相符传感器的 Skill，并精确核对产品。",
        )
        require(
            rid not in self.started and (self.fresh or rid not in self.runs.values()),
            "已有任务，请复用已登记的任务。用户明确要求重算时可提交一次新检测。",
        )
        key = "pi-maritime-" + rid + "-" + self.nonce
        state = self.rpc(tool, collection=COLLECTION, record_id=rid, idempotency_key=key)
        run = state["id"]
        require(
            re.fullmatch(UUID, run) and (not self.fresh or run not in self.runs),
            "返回的任务编号不符。",
        )
        self.runs[run] = rid
        self.started[rid] = run
        result = self.state(state, run)
        path = folder(RUNS / run)
        save(
            path / "ticket.json",
            {"record_id": rid, "run_id": run, "key": key, "collection": COLLECTION},
        )
        save(path / "record.json", self.records[rid])
        return dict(**result, submitted=True, fresh=self.fresh)

    def state(self, data, run):
        rid = data["source"]["record_id"]
        require(
            data["id"] == run
            and re.fullmatch(RID, rid)
            and data["source"]["collection"] == COLLECTION
            and data["sensor"] == "sentinel-" + rid[1]
            and self.runs[run] in (None, rid),
            "任务与集合、产品或传感器不一致。",
        )
        self.runs[run] = rid
        self.history_ids.add(rid)
        status = data["status"]
        require(
            status in {"queued", "running", "succeeded", "failed", "cancelled", "pending"},
            "未知的任务状态。",
        )
        self.states[run] = data
        err = data.get("error") or {}
        return {
            "record_id": rid,
            "run_id": run,
            "status": status,
            "phase": data["phase"],
            "result_available": data["result_available"],
            "error_code": err.get("code") if isinstance(err, dict) else None,
            "submitted_this_turn": run in self.started.values(),
        }

    def status(self, run_id, wait=False):
        require(run_id in self.runs, "只能查看明确提供或本轮核实的任务。")
        return self.state(self.rpc(STATUS, run_id=run_id), run_id)

    def result(self, **args):
        from .maritime_results import query

        return query(self, **args)

    def report(self, selection):
        from .maritime_results import view

        return view(self, selection)
