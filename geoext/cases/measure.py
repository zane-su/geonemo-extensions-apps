"""Run the repository's offline scripts unchanged, keeping their request/response envelopes."""

from __future__ import annotations

import json
import math
import re
import statistics
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from functools import lru_cache

from geoext.settings import BASE, SRC, save

from . import DAY_B, INPUTS, REV, SKILLS, UV, check, digest, read, verify_source_files
from .fixtures import stage_fixture

CHANGE = "change-analysis"
SEARCH = "imagery-discovery"
WATER = "gkb-publish"
COMMANDS = {
    "change": (CHANGE, "analyze_change", "analyze"),
    "overlap": (SEARCH, "verify_raster_overlap", "verify"),
    "pairs": (SEARCH, "analyze_bbox_overlap", "aligned-sets"),
    "depth": (SEARCH, "analyze_bbox_overlap", "hotspots"),
    "level": (WATER, "assess_measurements", "assess"),
}


def skill(key):
    return SKILLS / ("geonemo-" + key)


@lru_cache
def checked_revision():
    commit = subprocess.check_output(
        ["git", "-C", str(SRC), "rev-parse", "HEAD"], text=True
    ).strip()
    check(commit == REV, "GeoNeMo 固定版本发生变化")
    paths = ["skills/skills/geonemo-" + name for name in (CHANGE, SEARCH, WATER)]
    paths += ["reference/orchestration/nemo/src/geonemo_agents/providers.py"]
    subprocess.run(["git", "-C", str(SRC), "diff", "--quiet", "HEAD", "--", *paths], check=True)
    return commit


def examples(key):
    checked_revision()
    doc = (skill(key) / "references/examples.md").read_text()
    return [json.loads(x) for x in re.findall(r"```json\n(.*?)\n```", doc, re.DOTALL)]


def invoke(which, payload, folder, name):
    checked_revision()
    key, script, cmd = COMMANDS[which]
    py = skill(key) / "scripts" / (script + ".py")
    args = [sys.executable, "-B", str(py), cmd]
    if which in ("change", "overlap"):
        args = [
            str(UV),
            "run",
            "--offline",
            "--locked",
            "--script",
            str(py),
            cmd,
            "--staging-dir",
            str(folder.resolve()),
        ]
    if which == "change":
        (folder / "change-out").mkdir(exist_ok=False)
        args += ["--output-dir", "change-out"]
    save(folder / (name + "-input.json"), payload)
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "TZ": "UTC",
        "HOME": str(BASE / "home"),
        "UV_CACHE_DIR": str(BASE / "cache/uv"),
        "UV_NO_CONFIG": "1",
        "UV_PYTHON_DOWNLOADS": "never",
        "OPENBLAS_NUM_THREADS": "1",
        "OMP_NUM_THREADS": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PROJ_NETWORK": "OFF",
        "GDAL_PAM_ENABLED": "NO",
    }
    proc = subprocess.run(
        args,
        cwd=folder,
        env=env,
        text=True,
        capture_output=True,
        check=False,
        input=json.dumps(payload, allow_nan=False),
        timeout=90,
    )
    if not proc.stdout:
        raise RuntimeError(f"无法运行 {script}，请核实 uv 锁定依赖。{proc.stderr[:170]}")
    out = json.loads(proc.stdout)
    save(folder / (name + ".json"), out)
    if proc.returncode or out.get("ok") is not True:
        raise RuntimeError(f"{script} 未通过输入检查 {str(out.get('error'))[:180]}")
    if which == "change":
        d = out["data"]
        check(
            d["schema_version"] == "geo_change.v3"
            and d["status"] == out["status"]
            and out["status"] in ("detected", "no_material_change", "indeterminate"),
            "变化输出协议错误",
        )
        for slot in ("before", "after"):
            check(d[slot]["sha256"] == digest(folder / payload[slot]["file"]), "变化输入摘要不一致")
        files = {x["file"]: x["sha256"] for x in d["evidence"]}
        check(
            set(files) == {"change-out/difference.png", "change-out/change-mask.png"}
            and all(digest(folder / file) == sha for file, sha in files.items()),
            "变化证据摘要不一致",
        )
    if which == "overlap":
        check(out["status"] == "complete", "有效掩膜不可用于判读")
        for row in out["data"]["rasters"]:
            check(row["sha256"] == digest(folder / row["file"]), "重叠输入摘要不一致")
    return out


def official_change(folder):
    times, payload, reference, _ = examples(CHANGE)
    for slot in ("before", "after"):
        stage_fixture(folder, payload[slot]["file"], reference["data"][slot]["sha256"])
    out = invoke("change", payload, folder, "change")
    d, expected = out["data"], reference["data"]
    check(out == reference, "变化分析返回与官方完整示例不一致")
    return {
        "times": times,
        "result": out,
        "synthetic": True,
        "source_kind": "locally_reconstructed",
        "upstream_tiff_sha256": {k: expected[k]["sha256"] for k in ("before", "after")},
        "source_bytes_equal": [
            d[k]["sha256"] == expected[k]["sha256"] for k in ("before", "after")
        ],
        "png_hashes_match": True,
        "output_matches_reference": True,
    }


def matches_documented(actual, reference):
    """The catalog documentation prints representative fields, omitting some extra outputs."""
    if isinstance(reference, dict):
        return isinstance(actual, dict) and all(
            k in actual and matches_documented(actual[k], v) for k, v in reference.items()
        )
    if isinstance(reference, list):
        return (
            isinstance(actual, list)
            and len(actual) == len(reference)
            and all(matches_documented(x, y) for x, y in zip(actual, reference, strict=True))
        )
    return actual == reference


def official_match(folder):
    _, payload, ref, pixels, mask_ref = examples(SEARCH)
    pairs = invoke("pairs", payload, folder, "pairs")
    verify_pairs(pairs, payload["records"])
    check(not pairs["truncated"] and matches_documented(pairs, ref), "目录匹配结果与官方示例不一致")
    depth = invoke(
        "depth", {"records": payload["records"], "minimum_count": 2, "limit": 3}, folder, "hotspots"
    )
    check(depth["data"]["maximum_depth"] == 3, "最大覆盖深度错误")
    # Independent mask demonstration from example 3, not the pair selected above.
    ref_masks = mask_ref["data"]
    for raster, ref_row in zip(pixels["rasters"], ref_masks["rasters"], strict=True):
        stage_fixture(folder, raster["file"], ref_row["sha256"])
    result = invoke("overlap", pixels, folder, "valid-overlap")
    check(result == mask_ref, "有效掩膜验证返回与官方完整示例不一致")
    return {
        "pairs": pairs,
        "hotspots": depth,
        "masks": result,
        "synthetic": True,
        "all_documented_fields_match": True,
        "mask_output_matches_reference": True,
        "mask_source_kind": "locally_reconstructed",
        "independent_examples": True,
        "upstream_tiff_sha256": [r["sha256"] for r in ref_masks["rasters"]],
        "source_bytes_equal": [
            x["sha256"] == y["sha256"]
            for x, y in zip(result["data"]["rasters"], ref_masks["rasters"], strict=True)
        ],
    }


def co_temporal_levels(doc, forecast):
    check(doc["metadata"]["id"] == "9410660" and len(doc["data"]) == 31 * 24, "站号或小时数有误")
    start = datetime(2026, 9, 14, tzinfo=timezone.utc)
    daily = []
    for i, (x, y) in enumerate(zip(doc["data"], forecast["predictions"], strict=True)):
        time = start + timedelta(hours=i)
        check(
            x["t"] == y["t"] == time.strftime("%Y-%m-%d %H:%M")
            and math.isfinite(float(x["v"]))
            and math.isfinite(float(y["v"])),
            "观测和预报时间或数值不一致",
        )
        if time.hour == 18:
            check(x["f"] == "0,0", "选用的小时水位存在质量标记")
            daily.append(
                dict(**x, prediction=y["v"], residual=str(Decimal(x["v"]) - Decimal(y["v"])))
            )
    check(len(daily) == 31 and daily[-1]["t"] == DAY_B + " 18:00", "真实水位样本数有误")
    return daily


def water(folder):
    from .sources import GAUGE, PREDICTIONS

    payload, reference, draft, *_ = examples(WATER)
    official = invoke("level", payload, folder, "official-level")
    check(official == reference, "水位示例未能复现官方结果")
    check(
        draft["artifact"]["measures"] == payload["current"]
        and draft["artifact"]["extensions"]["urn:example:assessment:v1"]["z_score"]
        == official["data"]["assessments"]["water_level"]["z_score"],
        "示例草稿与计算结果不一致",
    )
    save(folder / "official-draft-unpublished.json", draft)
    verified = verify_source_files()
    check(verified["gauge"] == GAUGE, "水位站请求口径有变动")
    doc = read(INPUTS / "noaa-hourly.json")
    hourly = co_temporal_levels(doc, read(INPUTS / "noaa-predictions.json"))
    subject = "NOAA-9410660-MLLW"

    def measure(x):
        return {
            "water_level": {"value": float(x["v"]), "unit": "m", "method": "hourly_height_gmt_18"},
            "tide_residual": {
                "value": float(x["residual"]),
                "unit": "m",
                "method": "observed_minus_predicted_gmt_18",
            },
        }

    history = [
        {"subject": subject, "artifact_id": subject + "-" + x["t"][:10], "measures": measure(x)}
        for x in hourly[:-1]
    ]
    real = invoke(
        "level",
        {
            "subject": subject,
            "history": history,
            "history_complete": True,
            "minimum_samples": 30,
            "current": measure(hourly[-1]),
            "deviation_sigma": 2.0,
        },
        folder,
        "noaa-level",
    )
    for name, key in (("water_level", "v"), ("tide_residual", "residual")):
        r = real["data"]["assessments"][name]
        seq = [float(x[key]) for x in hourly]
        avg, sigma = statistics.mean(seq[:-1]), statistics.stdev(seq[:-1])
        score = (seq[-1] - avg) / sigma
        check(
            r["samples"] == 30
            and math.isclose(r["mean"], avg)
            and math.isclose(r["sample_standard_deviation"], sigma)
            and math.isclose(r["z_score"], score)
            and r["status"] == ("deviates" if abs(score) >= 2 else "within_baseline"),
            "真实水位独立统计校验未通过",
        )
    return {
        "official": official,
        "sample": payload,
        "real": real,
        "station": doc["metadata"],
        "datum": "MLLW",
        "source_url": verified["gauge"],
        "prediction_url": PREDICTIONS,
        "prediction_sha256": digest(INPUTS / "noaa-predictions.json"),
        "hourly": hourly,
        "time_zone": "UTC",
        "gkb_written": False,
        "sha256": digest(INPUTS / "noaa-hourly.json"),
    }


def optical_change(folder, sources):
    check(
        len(sources) == 2 and all(s["asset_id"] == "rgb-10m" for s in sources),
        "必须选择两期光学窗口",
    )
    result = invoke(
        "change",
        {
            "before": sources[0],
            "after": sources[1],
            "threshold": 0.25,
            "minimum_region_pixels": 4,
            "region_limit": 200,
            "max_pixels": 100000,
        },
        folder,
        "port-change",
    )
    check(not result["truncated"], "请先核对变化区域截断情况")
    return result


def verify_pairs(out, records):
    known = {(r["collection"], r["record_id"]): r for r in records}
    for group in out["data"]["sets"]:
        members = [known[(v["collection"], v["record_id"])] for v in group["records"]]
        check(
            len(members) == 2
            and {(r["modality"], r["sensor"]) for r in members}
            == {("eo", "sentinel-2"), ("sar", "sentinel-1")},
            "候选组没有同时包含一幅 Sentinel-2 光学与一幅 Sentinel-1 雷达影像",
        )


def match_windows(folder, rows, discovery, assets):
    # d7d7f93 interpolates "required_modalitys" internally. Use the supported
    # required_sensors constraint as well and independently validate every set.
    params = {
        "records": discovery["records"],
        "set_size": 2,
        "required_modalities": ["eo", "sar"],
        "required_sensors": ["sentinel-1", "sentinel-2"],
        "minimum_coverage": 0.5,
        "minimum_iou": 0.3,
        "rank_by": "alignment",
        "limit": 3,
    }
    out = invoke("pairs", params, folder, "port-pairs")
    verify_pairs(out, discovery["records"])
    check(
        not out["truncated"]
        and not out["data"]["evaluation_truncated"]
        and len(out["data"]["sets"]) == 2,
        "真实候选组不完整",
    )
    lookup = {row["id"]: (row, asset) for row, asset in zip(rows, assets, strict=True)}
    options = []
    for group in out["data"]["sets"]:
        eo, sar = sorted(
            [lookup[rec["record_id"]] for rec in group["records"]], key=lambda x: x[0]["modality"]
        )
        check((eo[0]["modality"], sar[0]["modality"]) == ("eo", "sar"), "模态不符合")
        gap = abs(
            (
                datetime.fromisoformat(eo[0]["acquired_at"])
                - datetime.fromisoformat(sar[0]["acquired_at"])
            ).total_seconds()
        )
        options.append((gap, eo, sar, group))
    gap, eo, sar, chosen = min(options, key=lambda x: x[0])
    check(
        all(
            x[3]["minimum_pairwise_iou"] >= params["minimum_iou"]
            and x[3]["minimum_common_coverage"] >= params["minimum_coverage"]
            for x in options
        )
        and len({x[1][0]["id"] for x in options}) == 2,
        "配对重复或未达到最低重叠率",
    )
    mask = invoke(
        "overlap", {"rasters": [eo[1], sar[1]], "max_pixels": 100000}, folder, "port-overlap"
    )
    return {
        "pairs": out,
        "selected": chosen,
        "gap_seconds": gap,
        "choice": "smallest_time_gap_among_qualified",
        "options": [
            {
                "eo": a[0]["id"],
                "sar": b[0]["id"],
                "gap_seconds": seconds,
                "bbox_iou": g["minimum_pairwise_iou"],
            }
            for seconds, a, b, g in options
        ],
        "eo": eo[0]["id"],
        "sar": sar[0]["id"],
        "masks": mask,
    }
