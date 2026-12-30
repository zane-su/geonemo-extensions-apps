"""Bounded free-text search, spatial filtering and temporal inspection for Pi."""

import math
import re
from datetime import date

from .. import live
from . import vision
from .index import load_index, require

LOCATION = "切片中心坐标为 WGS84。候选按地点去重，图文余弦用于排序，不能解释为概率。"
CAUTION = "岛状地物可能是人工结构，影像无法确认天然成因。"
NO_HIT = "在已复核的候选中未找到清晰匹配，不能据此断言区域内不存在该目标。"


def phrase(s, limit=80):
    return isinstance(s, str) and 0 < len(s.strip()) <= limit and all(c.isprintable() for c in s)


def check_dates(dates):
    if dates is None:
        return
    try:
        ok = isinstance(dates, list) and 1 <= len(dates) <= 16 and len(set(dates)) == len(dates)
        ok = ok and all(date.fromisoformat(d).isoformat() == d for d in dates)
    except (ValueError, TypeError):
        ok = False
    require(ok, "请使用不重复的 YYYY-MM-DD 日期。")


def distance(a, b, x, y):
    first, second = math.radians(b), math.radians(y)
    s = (
        math.sin((first - second) / 2) ** 2
        + math.cos(first) * math.cos(second) * math.sin(math.radians(a - x) / 2) ** 2
    )
    return 12742.0176 * math.asin(math.sqrt(min(1, s)))


def check_search(topics, k, dates, bbox, near, exclude, place):
    require(
        isinstance(topics, list)
        and 1 <= len(topics) <= 4
        and all(phrase(x) for x in topics)
        and len(set(x.strip().casefold() for x in topics)) == len(topics),
        "请提供 1 到 4 个不同的场景短语。",
    )
    require(
        type(k) is int and 1 <= k <= 8 and k * len(topics) <= 16,
        "每类可选 1 至 8 处，单轮最多 16 处。",
    )
    check_dates(dates)
    if bbox is not None:
        require(live.in_bounds(bbox), "范围应按西、南、东、北排列，使用 WGS84 度数。")
    if near is not None:
        require(
            len(near) == 3
            and all(math.isfinite(x) for x in near)
            and -180 <= near[0] <= 180
            and -90 <= near[1] <= 90
            and 0 < near[2] <= 200,
            "附近检索需要经度、纬度、半径（公里，0 到 200）。",
        )
    if exclude is not None:
        require(
            len(exclude) <= 64 and all(re.fullmatch(r"r\d{1,5} c\d{1,5}", s) for s in exclude),
            "排除地点应使用已显示的 r行号 c列号。",
        )
    require(place is None or phrase(place, 60), "请核对地点描述。")


def covered(place):
    # No network geocoding. Do not silently replace a requested place by this sample.
    if not place:
        return True
    value = re.sub(r"[\s,，、·/和与及-]+", "", place.lower())
    for name in (
        "美国",
        "加利福尼亚州",
        "加州",
        "洛杉矶港",
        "洛杉矶",
        "长滩港",
        "长滩市",
        "长滩",
        "longbeach",
        "losangeles",
        "california",
        "portof",
        "port",
        "harbor",
        "usa",
        "本地",
        "本机",
        "当前",
        "样区",
        "附近",
        "周边",
        "区域",
        "及其",
        "海域",
        "海岸",
        "海面",
        "沿海",
        "港区",
        "湾区",
    ):
        value = value.replace(name, "")
    return not value


def eligible(index, dates, bbox, near, exclude):
    for key, doc in index.entries.items():
        day, row, col = key
        if (dates is not None and day not in dates) or f"r{row} c{col}" in (exclude or []):
            continue
        x, y = doc["locator"]["center_lon"], doc["locator"]["center_lat"]
        if bbox and not (bbox[0] <= x <= bbox[2] and bbox[1] <= y <= bbox[3]):
            continue
        if near and distance(x, y, *near[:2]) > near[2]:
            continue
        yield key


def shortlist(index, ranked, pool, plan, k):
    geometry = plan["geometry"]
    best = {}
    for key, score, rank in ranked:
        if key not in pool:
            continue
        evidence = index.features[key]
        w, land = evidence["water"], evidence["land"]
        if evidence["valid"] < 0.8:
            continue
        bonus = 0.0
        if geometry == "islet":
            if not evidence["isolated"]:
                continue
            feature = max(evidence["isolated"], key=lambda x: x["visible_share"])
            bonus = 0.025 * feature["visible_share"] - 0.035 * int(feature["cross_border"])
        elif geometry == "shore":
            if min(w, land) < 0.045:
                continue
            bonus = 0.015 * min(1.0, min(w, land) / 0.25)
        elif (geometry == "land" and land < 0.42) or (geometry == "sea" and w < 0.5):
            continue
        point = key[1:]
        if point not in best or best[point][0] < score + bonus:
            best[point] = (score + bonus, key, score, rank)
    picked = sorted(best.values(), reverse=True)
    # This is a conservative, release-specific shortlist, never an absence test.
    # Isolated land has an additional independent, repeatable spectral signal.
    floor = 0.19 if geometry == "islet" else 0.255
    selected = [item[1:] for item in picked if item[2] >= floor]
    return selected[: min(12, k + 3)], dict(
        spatial_candidates=len(best), min_cosine=floor, above_threshold=len(selected)
    )


def guard_verdict(observation):
    return observation["verdict"] == "clear" and not re.search(
        "无法|难以|不符|疑似|不能确认|模糊|不确定|看不清|不明显|未见|辨不清|不能辨|可能是",
        observation["evidence"],
    )


async def group(index, plan, ranked, proof, pool, k, near):
    selected, bounds = shortlist(index, ranked, pool, plan, k)
    output = dict(
        topic=plan["topic"], plan=plan, search=proof, screening=bounds, items=[], checked=0
    )
    if not selected:
        output.update(note="没有通过图文及空间条件的候选，不能判断区域内是否存在该目标。")
        return output
    keys = [row[0] for row in selected]
    observations, stats = await vision.review(plan, keys)
    output.update(checked=len(keys), visual_review=stats)
    for (key, score, rank), obs in zip(selected, observations, strict=True):
        if not guard_verdict(obs):
            continue
        f = index.features[key]
        row = index.describe(key)
        row.update(
            cosine=round(score, 5),
            local_rank=rank,
            evidence=obs["evidence"].strip(),
            water_fraction=f["water"],
            rank=len(output["items"]) + 1,
            ranking_source="numpy_remoteclip",
        )
        if near:
            row["distance_km"] = round(distance(row["lon"], row["lat"], *near[:2]), 3)
        if plan["geometry"] == "islet":
            row["shape"] = max(f["isolated"], key=lambda x: x["visible_share"])
        output["items"].append(row)
        if len(output["items"]) >= k:
            break
    if not output["items"]:
        output["note"] = NO_HIT
    elif plan["geometry"] == "islet":
        output["note"] = CAUTION
    return output


async def search(topics, k=3, dates=None, bbox=None, near=None, exclude=None, place=None):
    check_search(topics, k, dates, bbox, near, exclude, place)
    trace = []
    filters = dict(dates=dates, bbox=bbox, near=near, exclude=exclude, place=place, k=k)
    async with live.client(trace, imagery=True) as call:
        index = await load_index(call)
        available = covered(place)
        pool = set(eligible(index, dates, bbox, near, exclude)) if available else set()
        result = dict(
            **index.summary(),
            filters=filters,
            eligible=len(pool),
            groups=[],
            mcp_calls=trace,
            verified=True,
            display="scene_gallery",
            missing_dates=sorted(set(dates or []) - set(index.days)),
            note=LOCATION,
            model="RemoteCLIP ViT-B/32 + Qwen4",
        )
        if not pool:
            note = (
                "所给地点不在可确认的本机样区。请使用样区内的 WGS84 范围。"
                if not available
                else "本机库没有符合所给日期、区域或排除条件的切片。"
            )
            result["groups"] = [dict(topic=t, items=[], checked=0, note=note) for t in topics]
            return result
        plans, result["planning"] = await vision.plan(topics)
        vectors = await vision.worker.encode(plans)
        searches = [index.search(v) for v in vectors]
    # Release the GeoNeMo session before the longer vision pass on the single GPU slot.
    for plan, (ranked, proof) in zip(plans, searches, strict=True):
        result["groups"].append(await group(index, plan, ranked, proof, pool, k, near))
    return result


async def inspect(row, col, dates=None, focus="同一位置的地物和可见变化"):
    check_dates(dates)
    require(
        type(row) is int
        and type(col) is int
        and 0 <= row <= 10980
        and 0 <= col <= 10980
        and phrase(focus, 150),
        "请提供已返回的切片行、列和简短观察焦点。",
    )
    trace = []
    async with live.client(trace, imagery=True) as call:
        idx = await load_index(call)
    keys = [
        (d, row, col)
        for d in idx.days
        if (not dates or d in dates) and (d, row, col) in idx.entries
    ]
    result = dict(
        **idx.summary(),
        verified=True,
        display="scene_series",
        mcp_calls=trace,
        focus=focus,
        items=[],
        missing_dates=sorted(set(dates or []) - set(idx.days)),
    )
    if not keys:
        return dict(result, note="该日期或网格没有登记的影像，未改用邻近切片。")
    shapes = {
        key: max(idx.features[key]["isolated"], key=lambda x: x["visible_share"])
        for key in keys
        if idx.features[key]["isolated"]
    }
    data, result["visual_review"] = await vision.inspect(keys, focus, shapes)
    for i, key in enumerate(keys, 1):
        feature = idx.features[key]
        item = dict(
            idx.describe(key), evidence=data[str(i)], water_fraction=feature["water"], rank=i
        )
        if key in shapes:
            item["shape"] = shapes[key]
        result["items"].append(item)
    note = []
    if shapes:
        note.append(f"所选 {len(keys)} 期中，{len(shapes)} 期检测到周围以水体为主的紧凑地物。")
    # The server knows the sample count. Don't repeat model-estimated counts as evidence.
    if not re.search(r"[一二两三四五六七八九十\d]+\s*(?:张|幅|个)?(?:图|期|景)", data["summary"]):
        note.append(data["summary"])
    if len(keys) > 1:
        note.append("仅反映各期采集时点，无法判断两次观测之间是否连续存在。")
    if any("shape" in r for r in result["items"]):
        note.append(CAUTION)
    result["note"] = " ".join(note)
    return result
