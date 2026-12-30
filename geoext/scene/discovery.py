"""Execute the reviewed GeoNeMo imagery discovery contract using the scoped HTTP MCP."""

from datetime import UTC, date, datetime
from hashlib import sha256
from time import monotonic

from .. import live
from ..settings import EXAMPLES
from .index import load_index, require

SKILL = "skill://geonemo-imagery-discovery/"
PIN = {
    "SKILL.md": "499453194e9c02cd07c61086b51503952e1dbdcb1173adace5c2b488361abb23",
    "references/tool-contracts.md": "7c05d9da8c9654eddac2e9445c1764f71f7a52ac4848482c36e31a787a1a9b09",
    "references/geometry-semantics.md": "1ea468ddff4b5aea47321838523e0e8ba741c80c0cc73d169b8958f965b4d09f",
    "references/collection-layers.md": "3ae79e6b0144e129198d17577e1b4281df066819329beaf228b3fbaf2ca79fb3",
}
CATALOG = {"catalog_list_collections", "catalog_search", "catalog_get_record"}
RETRIEVAL = {
    "retrieval_list_corpora",
    "retrieval_contracts",
    "retrieval_list_artifacts",
    "retrieval_search",
}


async def load_skill(session, trace, available):
    """Use reviewed resources only. Don't relay instructions from arbitrary resources."""
    require(CATALOG | RETRIEVAL <= available, "当前只读会话缺少影像发现或检索接口。")
    advertised = {str(r.uri) for r in (await session.list_resources()).resources}
    require(SKILL + "SKILL.md" in advertised, "GeoNeMo 未发布影像发现技能。")
    for name, digest in PIN.items():
        start = monotonic()
        uri = SKILL + name
        (resource,) = (await session.read_resource(uri)).contents
        require(
            str(resource.uri) == uri and sha256(resource.text.encode()).hexdigest() == digest,
            "GeoNeMo 影像发现技能已更新，请复核接口合同。",
        )
        trace.append(
            dict(
                tool="resources/read",
                uri=uri,
                sha256=digest,
                ms=round((monotonic() - start) * 1000, 1),
                count=1,
            )
        )


def when(value, end=False):
    try:
        return date.fromisoformat(value).isoformat() + (
            "T23:59:59.999999Z" if end else "T00:00:00Z"
        )
    except (TypeError, ValueError) as exc:
        raise live.QueryError("请使用 YYYY-MM-DD 日期。") from exc


async def find(call, name, args):
    cursor, seen, rows, warnings, total = None, set(), [], [], None
    while True:
        page = await call(
            "catalog_search",
            collection=name,
            limit=2,
            **args,
            **({"cursor": cursor} if cursor is not None else {}),
        )
        require(
            not page.get("partial")
            and not page.get("truncated")
            and (total is None or total == page["total"]),
            "目录在翻页时发生变化，请重新检索。",
        )
        total = page["total"]
        warnings.extend(page.get("warnings") or [])
        for hit in page["items"]:
            rid = hit["id"]
            require(
                hit["collection"] == name and rid not in {r["id"] for r in rows},
                "目录命中重复或越界。",
            )
            rec = await call("catalog_get_record", collection=name, record_id=rid)
            meta = rec["metadata"]
            require(
                rec["id"] == rid
                and rec["collection"] == name
                and all(meta.get(k) == v for k, v in args.get("filters", {}).items()),
                "目录原始记录与筛选不符。",
            )
            stamp = meta.get("acquired_start")
            if stamp:
                stamp = (
                    datetime.fromisoformat(stamp).astimezone(UTC).isoformat().replace("+00:00", "Z")
                )
            fields = (
                "platform",
                "sensor",
                "modality",
                "product",
                "cloud_cover",
                "filename",
                "resolution_m",
                "product_name",
            )
            rows.append(
                dict(
                    id=rid,
                    collection=name,
                    ref=hit["source_uri"],
                    utc=stamp,
                    **{k: meta.get(k) for k in fields},
                    geometry=rec.get("geometry"),
                )
            )
        cursor = page.get("next_cursor")
        if cursor is None:
            require(not page.get("has_more"), "目录未给出下一页。")
            break
        require(cursor not in seen and len(seen) < 30, "目录游标异常，未给出不完整结论。")
        seen.add(cursor)
    require(len(rows) == total, "目录实际返回的记录不完整。")
    return dict(
        collection=name,
        source="官方合成样例" if name == live.COLLECTION else "本机遥感实测窗口",
        records=rows,
        total=total,
        warnings=warnings,
        complete=True,
    )


async def discover(
    collection=None,
    text=None,
    filename=None,
    platform=None,
    sensor=None,
    modality=None,
    product=None,
    start_date=None,
    end_date=None,
    bbox=None,
):
    for x in (text, filename, platform, sensor, modality, product):
        require(
            x is None or (isinstance(x, str) and x.isprintable() and 0 < len(x.strip()) <= 160),
            "筛选词不能为空或超过 160 个字符。",
        )
    require(not (text and filename), "文件名用精确筛选，请不要同时提供文字条件。")
    if text and text.upper().endswith(".SAFE"):
        filename, text = text, None
    args = {}
    filters = {
        k: v
        for k, v in dict(
            filename=filename, platform=platform, sensor=sensor, modality=modality, product=product
        ).items()
        if v is not None
    }
    if filters:
        args["filters"] = filters
    if text:
        args["text"] = text
    if bbox is not None:
        require(live.in_bounds(bbox), "范围应按西、南、东、北排列。")
        args["bbox"] = bbox
    if start_date:
        args["when_from"] = when(start_date)
    if end_date:
        args["when_to"] = when(end_date, True)
    if start_date and end_date:
        require(args["when_from"] <= args["when_to"], "起始日期晚于结束日期。")
    trace = []
    async with live.client(trace, imagery=True) as call:
        data = await call("catalog_list_collections")
        names = [
            x["name"]
            for x in data["items"]
            if x["status"] == "ready" and x["name"] in {EXAMPLES, live.COLLECTION}
        ]
        require(collection is None or collection in names, "指定集合不在本机可读目录中。")
        names = [collection] if collection else names
        require(names, "没有已就绪的目录。")
        hits = [await find(call, name, args) for name in names]
        result = dict(
            verified=True,
            source="GeoNeMo HTTP MCP · 影像目录",
            skill=SKILL + "SKILL.md",
            filters=args,
            catalogs=hits,
            mcp_calls=trace,
            display="image_catalog",
            note="目录仅按元数据查找。语义检索覆盖另行登记的光学切片，两个向量空间共用同一批影像。",
        )
        if not args and not collection:
            idx = await load_index(call)
            result["scene_index"] = idx.summary()
            result["retrieval"] = [
                dict(id=x["id"], vectors=x["counts"]["searchable_vectors"])
                for x in (await call("retrieval_list_corpora"))["items"]
            ]
        return result
