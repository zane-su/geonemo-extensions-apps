"""Exact result pagination, post-detection filters and optional local Skill rendering."""

import hashlib
import json
import math
import re
import subprocess
import threading

from geoext.maritime import BASE, COLLECTION, ROOT
from geoext.settings import PY, basic, save

from .maritime import RESULT, require, source_day, valid_box
from .maritime_files import (
    PREVIEWS,
    QUERIES,
    RUNS,
    VIEWS,
    checked_file,
    digest,
    folder,
    port_box,
    publish,
    publish_selection,
    read,
    reference,
)

DATA = re.compile(r'<script id="report-data" type="application/json">(.*?)</script>', re.DOTALL)
# The loopback service may serve another chat during a CPU-only render. Serialize
# the expensive renderer and guard the small per-selection publication manifests.
_RENDER = threading.Lock()
_PUBLISH = threading.Lock()


def page_hash(page):
    value = json.dumps(
        page, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(value.encode()).hexdigest()


def inside(d, bounds):
    x, y = d["geometry"]["coordinates"]
    return bounds is None or bounds[0] <= x <= bounds[2] and bounds[1] <= y <= bounds[3]


def header(page):
    return {k: v for k, v in page.items() if k not in {"detections", "next_cursor"}}


def collect(g, run):
    """Only page traversal is automatic. All semantic decisions belong to the caller."""
    rid = g.runs[run]
    rec = g.records[rid]
    meta = rec["metadata"]
    pages = []
    rows = []
    ids = set()
    seen = set()
    cursor = None
    while True:
        page = g.rpc(
            RESULT,
            run_id=run,
            limit=200,
            **({"cursor": cursor} if cursor is not None else {}),
        )
        src = page["source"]
        require(
            page["run_id"] == run
            and page["sensor"] == g.states[run]["sensor"]
            and src["record_id"] == rid
            and src["collection"] == COLLECTION
            and src["tree_sha256"] == meta["source_checksum"]
            and src["canonical_product_name"] == meta["filename"]
            and page["provenance"]["worker_image"] == reference(rid)["worker"]
            and (not pages or header(page) == header(pages[0])),
            "结果的任务、来源或模型版本不一致。",
        )
        for d in page["detections"]:
            require(
                d["id"] not in ids
                and re.fullmatch(r"candidate-\d{6}", d["id"])
                and d["geometry"]["type"] == "Point"
                and inside(d, [-180, -90, 180, 90])
                and math.isfinite(d["confidence"])
                and 0 <= d["confidence"] <= 1
                and d["calibrated"] is False
                and d["score_type"] == ("objectness" if rid.startswith("s1") else "detector_score"),
                "重复的候选编号、无效几何或不支持的分数类型。",
            )
            ids.add(d["id"])
            rows.append(d)
        pages.append(page)
        cursor = page["next_cursor"]
        if cursor is None:
            break
        require(
            cursor not in seen and len(pages) <= 250 and page["detections"],
            "结果游标异常。",
        )
        seen.add(cursor)
    require(len(rows) == page["total"], "结果分页不完整，不能报告数量。")
    worker = read(BASE / "runs" / run / "result.json")
    require(
        header(worker) == header(page) and rows == worker["detections"],
        "MCP 结果与 CPU 原始输出不一致。",
    )
    return pages, rows


def point(d):
    lon, lat = d["geometry"]["coordinates"]
    return {
        "id": d["id"],
        "score": round(d["confidence"], 7),
        "lon": round(lon, 7),
        "lat": round(lat, 7),
    }


def chip_rows(g, chip, run, rid, rows):
    from geoext.previews import inventory
    from geoext.scene import name_at
    from geoext.settings import BASE as GEO

    rec = g.records[rid]
    day = source_day(rec)
    entry = g.chips.get((day, chip))
    require(
        entry
        and rid.startswith("s2")
        and entry["product_uri"] == rec["metadata"]["filename"]
        and entry["chip_size"] == 128
        and entry["gsd"] == 10,
        "该切片不能对应到所选光学产品，请核实日期与行列。",
    )
    row, col = entry["chip_row"], entry["chip_col"]
    file = name_at(row, col)
    image = inventory()[day, file]
    require(
        digest(image) == read(GEO / "artifacts/preview-sha256.json")[day + "/" + file],
        "切片校验失败。",
    )
    if run not in g.positions:
        result = subprocess.run(
            [PY, "-B", "-m", "geoext.maritime.chat_assets", "positions", rid, run],
            cwd=ROOT,
            env=basic(),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=True,
            timeout=120,
        )
        pixels = json.loads(result.stdout)
        require(
            pixels["run_id"] == run
            and pixels["record_id"] == rid
            and set(pixels["positions"]) == {d["id"] for d in rows},
            "候选位置与切片来源不一致。",
        )
        g.positions[run] = pixels["positions"]
    keep = []
    for d in rows:
        x, y = g.positions[run][d["id"]]
        if col <= x < col + 128 and row <= y < row + 128:
            keep.append(d)
    return keep, {
        "chip": chip,
        "window": [col, row, 128],
        "tile": f"/preview/{day}/{file}",
    }


def query(
    g,
    run_id,
    scope,
    min_score=0.0,
    top_k=None,
    bbox=None,
    candidate_id=None,
    chip=None,
    strict_min=False,
):
    run = run_id
    rid = g.runs.get(run)
    state = g.states.get(run, {})
    require(
        rid in g.records
        and rid[:2] in g.skills
        and state.get("status") == "succeeded"
        and state.get("result_available"),
        "请先精读产品，加载匹配的传感器 Skill 并确认任务成功。",
    )
    require(not g.fresh or g.started.get(rid) == run, "用户要求重算，不能用旧任务替代。")
    require((scope == "bbox") == bool(bbox), "仅 bbox 范围需要且必须携带坐标。")
    require((scope == "chip") == bool(chip), "切片范围必须使用已检索或明确指定的 chip。")
    bounds = port_box() if scope == "port" else valid_box(bbox) if scope == "bbox" else None
    if run not in g.pages:
        g.pages[run] = collect(g, run)
    else:
        g.trace.append(
            {
                "tool": "reuse_verified_pages",
                "run_id": run,
                "pages": len(g.pages[run][0]),
            }
        )
    pages, rows = g.pages[run]
    p = pages[0]
    if chip:
        area, window = chip_rows(g, chip, run, rid, rows)
    else:
        area, window = [d for d in rows if inside(d, bounds)], {}
    matched = sorted(
        (
            d
            for d in area
            if (d["confidence"] > min_score if strict_min else d["confidence"] >= min_score)
            and (not candidate_id or d["id"] == candidate_id)
        ),
        key=lambda d: (-d["confidence"], d["id"]),
    )
    selected = matched[:top_k]
    summary = dict(
        record_id=rid,
        run_id=run,
        date=source_day(g.records[rid]),
        sensor=p["sensor"],
        model=p["provenance"]["model"],
        score_type="objectness" if rid.startswith("s1") else "detector_score",
        total=len(rows),
        scope=scope,
        bbox=bounds,
        candidates_in_scope=len(area),
        min_score=float(min_score),
        top_k=top_k,
        candidate_id=candidate_id,
        matched=len(matched),
        selected=len(selected),
        pages=len(pages),
        limitations=p["limitations"],
        source_checksum=p["source"]["tree_sha256"],
        uncalibrated=True,
        **window,
    )
    if strict_min:
        summary["strict_min"] = True
    with _PUBLISH:
        uid, links = publish_selection(summary, selected)
    selection = "q" + str(len(g.queries) + 1)
    g.queries[selection] = (summary, uid, selected, links)
    return dict(
        **summary,
        selection=selection,
        links=links,
        display="maritime_results",
        sample=list(map(point, selected[:5])),
        selected_score_min=round(selected[-1]["confidence"], 7) if selected else None,
        selected_score_max=round(selected[0]["confidence"], 7) if selected else None,
        submitted_this_turn=run in g.started.values(),
    )


def report_prefix(g, rid, run, pages):
    """An archived report cannot be attached to another run even when counts match."""
    if (BASE / "evidence" / rid / "current.json").is_file() and reference(rid)["run_id"] == run:
        return f"{rid}/{run}/"
    work = folder(RUNS / run)
    staged = VIEWS / rid / run
    if not (staged / "public.json").is_file():
        if not (work / "ticket.json").is_file():
            save(
                work / "ticket.json",
                {"record_id": rid, "run_id": run, "collection": COLLECTION},
            )
        save(work / "record.json", g.records[rid])
        save(work / "pages.json", pages)
        save(work / "status.json", g.states[run])
        save(
            work / "proof.json",
            {
                "record": rid,
                "run_id": run,
                "count": pages[0]["total"],
                "pages_sha256": digest(work / "pages.json"),
            },
        )
        with (work / "local-report.log").open("a") as log:
            result = subprocess.run(
                [PY, "-B", "-m", "geoext.maritime.chat_assets", "report", rid, run],
                cwd=ROOT,
                env=basic(),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=2100,
                check=False,
            )
        require(result.returncode == 0, "本地官方报告生成失败，检测和导出仍然有效。")
    return f"live/{rid}/{run}/"


def view(g, selection):
    require(selection in g.queries, "只能展示本轮已经核实的结果。")
    info, uid, selected, links = g.queries[selection]
    run = info["run_id"]
    rid = info["record_id"]
    pages, rows = g.pages[run]
    p = pages[0]
    with _RENDER:
        prefix = report_prefix(g, rid, run, pages)
    manifest = read(checked_file(prefix + "report/manifest.json"))
    html = checked_file(prefix + "report/report.html")
    require(
        manifest["source"] == p["source"]
        and manifest["run_id"] == run
        and manifest["detector_provenance"] == p["provenance"]
        and manifest["result_page_sha256"] == list(map(page_hash, pages))
        and manifest["counts"]["detector_total"]
        == manifest["counts"]["table_candidates"]
        == len(rows),
        "报告与本轮 MCP 结果页不一致。",
    )
    for art in manifest["artifacts"]:
        file = checked_file(prefix + art["file"])
        require(file is not None, "本地报告缺少经校验的影像。")
    table = json.loads(DATA.search(html.read_text()).group(1))
    require(
        table["run_id"] == run
        and table["source"] == p["source"]
        and table["provenance"] == p["provenance"]
        and table["limitations"] == manifest["limitations"]
        and table["total"] == len(rows) == len(table["detections"]),
        "报告表格不能覆盖完整结果。",
    )
    by_id = {}
    extent = port_box()
    index = 0
    for n, (d, record) in enumerate(zip(rows, table["detections"], strict=True), 1):
        require(
            record["sequence"] == n and all(record[k] == v for k, v in d.items()),
            "报告候选与 MCP 结果不同。",
        )
        pixel = record.get("source_pixel")
        if info.get("window"):
            require(
                pixel == g.positions[run][d["id"]],
                "本地重投影和官方报告的像素位置不符。",
            )
        sprite = None
        if pixel and inside(d, extent):
            sprite = index
            index += 1
        by_id[d["id"]] = dict(**point(d), pixel=pixel, sprite=sprite)
    points = [by_id[d["id"]] for d in selected]
    previews = read(PREVIEWS / rid / "public.json")
    require(previews["source"] == p["source"], "预览影像产品校验失败。")
    bounds = info["bbox"]
    port = bounds is not None and inside_box(bounds, extent)
    image = prefix + "review/port.png" if port else f"previews/{rid}/full.webp"
    require(checked_file(image), "缺少叠图底图。")
    tiles = {}
    for d in points:
        if d["sprite"] is not None:
            sheet = d["sprite"] // 384
            file = prefix + f"review/details-{sheet:03d}.png"
            if sheet not in tiles:
                require(checked_file(file), "缺少候选原图。")
                tiles[sheet] = "/maritime/" + file
    links = dict(
        **links,
        report="/maritime/" + prefix + "report/report.html",
        map="/maritime/view/" + uid,
    )
    directory = QUERIES / uid
    url = f"/maritime/queries/{uid}/map.json"
    save(
        directory / "map.json",
        dict(
            **info,
            links=links,
            points=points,
            image=info.get("tile") or "/maritime/" + image,
            grid=previews["grid"],
            port_box=extent if port else None,
            sheets=tiles,
            pixel_window={"side": 113, "columns": 16, "per_sheet": 384},
        ),
    )
    with _PUBLISH:
        publish(directory, ["selection.csv", "selection.geojson", "map.json"], query=info)
    return {
        "display": "maritime_map",
        "selection": selection,
        "record_id": rid,
        "run_id": run,
        "selected": len(points),
        "source": "local_skill_renderer",
        "table_count": len(rows),
        "report_hash": digest(html),
        "links": links,
        "data": url,
        "mapped": sum(port or bool(d["pixel"]) for d in points),
    }


def inside_box(small, big):
    return big[0] <= small[0] and big[1] <= small[1] and big[2] >= small[2] and big[3] >= small[3]
