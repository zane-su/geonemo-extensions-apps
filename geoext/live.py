"""Read-only tools using the local HTTP MCP and GeoNeMo catalog/retrieval contracts."""

from __future__ import annotations

import asyncio
import math
import re
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from time import monotonic

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from .settings import DATASET, MCP, READ_TOOLS

COLLECTION = "preview-imagery"
DEFAULT_BBOX = [-122.6, 37.6, -122.0, 37.9]


class QueryError(RuntimeError):
    pass


@asynccontextmanager
async def client(trace, *, imagery=False):
    async with (
        httpx.AsyncClient(
            timeout=48,
            headers={"Authorization": "Bearer local"},
            trust_env=False,
            follow_redirects=False,
        ) as http,
        streamable_http_client(MCP, http_client=http, terminate_on_close=False) as (r, w, _),
        ClientSession(r, w) as session,
    ):
        await session.initialize()
        available = {t.name for t in (await session.list_tools()).tools}
        if imagery:
            from .scene.discovery import load_skill

            await load_skill(session, trace, available)

        async def read(name, **args):
            if name not in READ_TOOLS or name not in available:
                raise QueryError("GeoNeMo 只读工具不可用。")
            start = monotonic()
            x = await session.call_tool(name, args)
            if x.isError or not isinstance(x.structuredContent, dict):
                raise QueryError(f"GeoNeMo 的 {name} 未返回有效结果。")
            data = x.structuredContent
            trace.append(
                dict(
                    tool=name,
                    ms=round((monotonic() - start) * 1000, 1),
                    count=len(data["items"]) if isinstance(data.get("items"), list) else 1,
                )
            )
            return data

        yield read


def in_bounds(box):
    return (
        len(box) == 4
        and all(math.isfinite(x) for x in box)
        and -180 <= box[0] < box[2] <= 180
        and -90 <= box[1] < box[3] <= 90
    )


async def pages(call, tool, **args):
    cursor = None
    seen = set()
    while True:
        data = await call(tool, **args, **({"after": cursor} if cursor else {}))
        yield data["items"]
        cursor = data.get("next_after")
        if not cursor:
            return
        if cursor in seen or len(seen) >= 50:
            raise QueryError("目录分页未正常结束。")
        seen.add(cursor)


async def cloud(bbox=None, platform="fixture-sat"):
    bbox = DEFAULT_BBOX if bbox is None else bbox
    if not in_bounds(bbox) or not platform or len(platform) > 64:
        raise QueryError("请核对范围和平台。范围依次为西、南、东、北。")
    trace = []
    candidates = []
    async with client(trace) as read:
        collections = await read("catalog_list_collections")
        info = next((x for x in collections["items"] if x["name"] == COLLECTION), None)
        if not info or info["status"] != "ready":
            raise QueryError("GeoNeMo 合成目录未就绪。")
        async for hits in pages(
            read,
            "catalog_search",
            collection=COLLECTION,
            bbox=bbox,
            filters={"platform": platform},
            limit=5,
        ):
            for hit in hits:
                lon, lat = hit["geometry"]["coordinates"]
                percent = float(hit["metadata"]["cloud_cover"])
                if (
                    not 0 <= percent <= 100
                    or hit["metadata"]["platform"] != platform
                    or not bbox[0] <= lon <= bbox[2]
                    or not bbox[1] <= lat <= bbox[3]
                    or hit["collection"] != COLLECTION
                ):
                    raise QueryError("返回记录超出查询条件。")
                candidates.append(
                    dict(
                        id=hit["id"], lon=lon, lat=lat, cloud_percent=percent, ref=hit["source_uri"]
                    )
                )
        candidates.sort(key=lambda c: (c["cloud_percent"], c["id"]))
        lowest = candidates[0]["id"] if candidates else None
        when = None
        if lowest:
            record = await read("catalog_get_record", collection=COLLECTION, record_id=lowest)
            if (
                record["id"] != lowest
                or record["metadata"]["cloud_cover"] != candidates[0]["cloud_percent"]
            ):
                raise QueryError("目录回读与候选记录不符。")
            when = (
                datetime.fromisoformat(record["metadata"]["acquired_start"])
                .astimezone(UTC)
                .isoformat()
                .replace("+00:00", "Z")
            )
    return dict(
        source="本机 GeoNeMo HTTP MCP · 官方合成目录 preview-imagery",
        platform=platform,
        bbox=bbox,
        candidates=candidates,
        lowest=lowest,
        acquired_at=when,
        mcp_calls=trace,
    )


def chip(x, rank=None):
    loc = x["locator"]
    if not re.fullmatch(r"dataset_[0-9a-f]{64}_[0-9a-f]{16}", x["artifact_id"]):
        raise QueryError("切片引用无效。")
    ref = f"retrieval://{DATASET}/{x['artifact_id']}"
    result = dict(
        date=loc["sensing_time"][:10], chip=f"r{loc['chip_row']} c{loc['chip_col']}", ref=ref
    )
    if rank is not None:
        result.update(rank=rank, score=round(float(x["score"]), 8))
    else:
        result.update(lat=loc["center_lat"], lon=loc["center_lon"])
    return result


async def similar(date_str, lat, lon, k=14):
    try:
        valid_date = date.fromisoformat(date_str).isoformat() == date_str
    except (TypeError, ValueError):
        valid_date = False
    if (
        not valid_date
        or not (-90 <= lat <= 90 and -180 <= lon <= 180)
        or type(k) is not int
        or not 1 <= k <= 14
    ):
        raise QueryError("请核对日期、经纬度和返回数量，最多 14 张。")
    trace = []
    result = dict(
        source="本机 GeoNeMo HTTP MCP · Sentinel-2 L2A · Clay v1.5",
        dataset=DATASET,
        date=date_str,
        mcp_calls=trace,
    )
    async with client(trace) as read:
        corpora = await read("retrieval_list_corpora")
        corpus = next((c for c in corpora["items"] if c["id"] == DATASET), None)
        if not corpus or corpus["counts"].get("searchable_vectors") != 910:
            raise QueryError("本机港口数据集尚未发布。")
        chips = []
        async for page in pages(read, "retrieval_list_artifacts", corpus_id=DATASET, limit=100):
            chips.extend(page)
        days = sorted({x["locator"]["sensing_time"][:10] for x in chips})
        result.update(total=len(chips), days=days)
        known = {x["artifact_id"]: x["locator"] for x in chips}
        if (
            len(chips) != 910
            or len(known) != 910
            or len(days) != 5
            or any(sum(x["sensing_time"][:10] == d for x in known.values()) != 182 for d in days)
        ):
            raise QueryError("在线数据集不完整，未使用历史检索代替。")
        eligible = [x for x in chips if x["locator"]["sensing_time"].startswith(date_str)]
        if not eligible:
            return dict(
                result, query=None, matches=[], note="给定日期没有可用切片，未执行相似检索。"
            )

        def difference(x):
            loc = x["locator"]
            return (loc["center_lat"] - lat) ** 2 + (loc["center_lon"] - lon) ** 2

        q = min(eligible, key=difference)
        profiles = (await read("retrieval_contracts"))["profiles"]
        profile = next(p["id"] for p in profiles if list(p["spaces"]) == [q["space_id"]])
        found = await read(
            "retrieval_search",
            request=dict(
                corpus_id=DATASET,
                profile_id=profile,
                queries={q["space_id"]: dict(kind="artifact", artifact_id=q["artifact_id"])},
                limit=k + 1,
            ),
        )
        if found["partial"]:
            raise QueryError("检索结果不完整，请检查索引。")
        raw = [m for item in found["items"] for m in item["matches"]]
        hits = [m for m in raw if m["artifact_id"] != q["artifact_id"]][:k]
        if (
            not any(m["artifact_id"] == q["artifact_id"] for m in raw)
            or len({m["artifact_id"] for m in hits}) != k
            or any(known.get(m["artifact_id"]) != m["locator"] for m in hits)
        ):
            raise QueryError("检索结果条数不足或有重复项。")
        by_day = {d: 0 for d in days}
        matches = [chip(m, i) for i, m in enumerate(hits, 1)]
        for x in matches:
            by_day[x["date"]] += 1
        if any(not math.isfinite(m["score"]) or m["score"] > 0 for m in matches) or any(
            a["score"] < b["score"] for a, b in zip(matches, matches[1:])
        ):
            raise QueryError("返回的负平方 L2 分数异常。")
        return dict(
            result,
            query=chip(q),
            matches=matches,
            by_date=by_day,
            note="已去掉查询图，score 是负平方 L2 分数，越接近 0 越相似。命中数不代表船舶数量。",
        )


async def verified(task):
    """Extract a safe diagnostic from MCP/AnyIO exception groups."""
    try:
        return await asyncio.wait_for(task, timeout=85)
    except Exception as exc:

        def diagnostic(error):
            if isinstance(error, QueryError):
                return str(error)
            if isinstance(error, BaseExceptionGroup):
                return next((msg for e in error.exceptions if (msg := diagnostic(e))), None)

        raise QueryError(
            diagnostic(exc) or "本机 GeoNeMo 服务或数据未就绪，本次没有可核实的检索结果。"
        ) from exc
