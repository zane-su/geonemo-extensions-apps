"""Execute reviewed examples. Only --prepare can fetch data and register the local collection."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from time import monotonic
from zipfile import ZIP_DEFLATED, ZipFile

from geoext.settings import BASE, REV, basic, save

from . import (
    ART,
    COLLECTION,
    INPUTS,
    LOCK,
    REPORT,
    UV,
    check,
    digest,
    measure,
    read,
    verify_source_files,
)

CHOICES = ("change", "match", "water", "all")


def bootstrap():
    from .catalog import register
    from .sources import prepare

    measure.checked_revision()
    env = dict(
        basic(), UV_CACHE_DIR=str(BASE / "cache/uv"), UV_NO_CONFIG="1", UV_PYTHON_DOWNLOADS="never"
    )
    if os.environ.get("CPU_OFFLINE") == "1":
        env.update(UV_OFFLINE="1")
    env.pop("NO_PROXY")
    env.pop("no_proxy")
    for command in ("change", "overlap"):
        key, script, _ = measure.COMMANDS[command]
        path = measure.skill(key) / "scripts" / f"{script}.py"
        subprocess.run(
            [UV, "run", "--locked", "--script", path, "--help"],
            env=env,
            timeout=360,
            stdout=subprocess.DEVNULL,
            check=True,
        )
    prepare()
    register()


def execute(root, case, *, agent=False, stamp=None):
    start = monotonic()
    check(case in CHOICES, "案例名称无效")
    selection = CHOICES[:3] if case == "all" else (case,)
    revision = measure.checked_revision()
    verify_source_files()
    stamp = stamp or datetime.now(timezone.utc)
    results = {
        "schema": "amd-examples-v1",
        "case": case,
        "created_utc": stamp.isoformat(),
        "revision": revision,
        "lock_sha256": digest(LOCK),
    }
    if any(x in selection for x in ("change", "match")):
        from .catalog import stage

        port = root / "port"
        rows, discovery, sources = stage(port, report=True)
        results.update(catalog=discovery, records=rows)
    for name in selection:
        directory = root / name
        directory.mkdir()
        if name == "change":
            from .vision import compare

            official = measure.official_change(directory)
            real = measure.optical_change(port, sources[:2])
            if real["status"] == "detected":
                visual = compare(port, real)
            else:
                visual = {
                    "available": False,
                    "validated": False,
                    "warnings": ["没有检出可供复核的变化区域"],
                }
            results[name] = {"official": official, "real": real, "visual": visual}
        elif name == "match":
            results[name] = {
                "official": measure.official_match(directory),
                "real": measure.match_windows(port, rows, discovery, sources),
            }
        else:
            results[name] = measure.water(directory)
    from .products import export

    results["products"] = export(root, results)
    results["elapsed_s"] = round(monotonic() - start, 3)
    return results


def gap_label(seconds):
    hours, remainder = divmod(round(seconds), 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours}时{minutes:02d}分{seconds:02d}秒"


def level_summary(row):
    return {
        "value_m": row["value"],
        "mean_m": round(row["mean"], 5),
        "samples": row["samples"],
        "sample_sd_m": round(row["sample_standard_deviation"], 5),
        "z": round(row["z_score"], 4),
        "status": row["status"],
    }


def compact(results):
    """Structured input to the local agent. Keep credentials, paths and model internals out."""
    out = {
        "verified": True,
        "case": results["case"],
        "geonemo": REV[:7],
        "source": "本机复算官方脚本与锁定实测数据",
        "elapsed_s": results["elapsed_s"],
    }
    if "catalog" in results:
        out["mcp_calls"] = results["catalog"]["mcp_calls"]
        out["collection"] = COLLECTION
        out["window"] = "洛杉矶港区，同一 1.28 km × 1.28 km 窗口，原生 10 m"
    if "change" in results:
        c = results["change"]
        demo = c["official"]
        d = c["real"]["data"]
        v = c["visual"]
        m = d["measurement"]
        q = d["quality"]
        dm = demo["result"]["data"]
        out["change"] = {
            "official_synthetic": {
                "reconstructed_tiffs": True,
                "tiff_sha256_match": all(demo["source_bytes_equal"]),
                "png_hashes_match": demo["png_hashes_match"],
                "changed": dm["measurement"]["changed_pixels"],
                "observable": dm["quality"]["observable_pixels"],
                "area_m2": round(dm["measurement"]["changed_area_km2"] * 1e6, 2),
            },
            "real_sentinel2": {
                "dates_utc": [x["acquired_at"][:10] for x in results["records"][:2]],
                "status": d["status"],
                "threshold": m["threshold"],
                "observable": q["observable_pixels"],
                "coverage_pct": round(100 * q["observable_fraction"], 2),
                "changed": m["changed_pixels"],
                "pct_of_observable": round(100 * m["changed_fraction_of_observable"], 4),
                "grid": "EPSG:6933",
                "area_m2": round(m["changed_area_km2"] * 1e6, 2),
                "regions_at_least_4px": len(d["regions"]),
            },
            "qwen4_vision": {
                "available": v["available"],
                "observation": v.get("reply", {}).get("answer"),
                "warnings": v["warnings"],
            },
            "limits": "仅表示归一化后的亮度变化。视觉只看右侧水道，不能确认目标身份、原因或持续性。",
        }
    if "match" in results:
        m = results["match"]
        demo = m["official"]
        winner = demo["pairs"]["data"]["sets"][0]
        masks = demo["masks"]["data"]
        real = m["real"]
        selected = real["selected"]
        valid = real["masks"]["data"]
        out["match"] = {
            "official_catalog": {
                "best": [x["record_id"] for x in winner["records"]],
                "bbox_iou": round(winner["minimum_pairwise_iou"], 6),
                "common_km2": round(winner["common_area_km2"], 6),
            },
            "separate_reconstructed_mask_example": {
                "tiff_sha256_match": all(demo["source_bytes_equal"]),
                "overlap": masks["valid_overlap_pixels"],
                "union": masks["valid_union_pixels"],
                "valid_iou": masks["valid_mask_iou"],
            },
            "real_pair": {
                "eo": "Sentinel-2 L2A RGB",
                "sar": "Sentinel-1 RTC VV",
                "candidates": len(real["options"]),
                "times_utc": {
                    x["modality"]: x["acquired_at"]
                    for x in results["records"]
                    if x["id"] in (real["eo"], real["sar"])
                },
                "chosen_by": "空间达标后取时间差最小",
                "gap": gap_label(real["gap_seconds"]),
                "bbox_iou": round(selected["minimum_pairwise_iou"], 6),
                "valid_iou": round(valid["valid_mask_iou"], 6),
                "overlap": valid["valid_overlap_pixels"],
                "union": valid["valid_union_pixels"],
                "valid_common_km2": round(valid["valid_overlap_area_km2"], 6),
            },
            "limits": "仅验证目录空间配对与有效掩膜交并比，不能证明亚像素配准、同一目标或语义一致。",
        }
    if "water" in results:
        w = results["water"]
        a = w["real"]["data"]["assessments"]
        out["water"] = {
            "threshold": "|z| ≥ 2",
            "official_synthetic": level_summary(
                w["official"]["data"]["assessments"]["water_level"]
            ),
            "real_NOAA_9410660": {
                "station": w["station"]["name"],
                "datum": w["datum"],
                "utc": w["hourly"][-1]["t"],
                "baseline": "此前 30 天每日 18:00 UTC",
                "height": level_summary(a["water_level"]),
                "predicted_m": float(w["hourly"][-1]["prediction"]),
                "observed_minus_predicted": level_summary(a["tide_residual"]),
            },
            "limits": "实测和预测来自潮位站，未用图像估算水位。统计偏离不代表灾害预警。未发布到 GKB。",
        }
    return out


def atomic_write(path, content):
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(content)
            tmp.flush()
            Path(tmp.name).replace(path)
        except BaseException:
            Path(tmp.name).unlink(missing_ok=True)
            raise


def bundle(root):
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as z:
        for file in sorted(root.rglob("*")):
            if file.is_file():
                check(
                    not file.is_symlink()
                    and file.suffix in {".tif", ".png", ".json", ".geojson", ".csv"},
                    "归档中出现预期外的文件",
                )
                z.write(file, file.relative_to(root).as_posix())
    return out.getvalue()


def publish(root, results):
    """Finish and verify the whole run before making the latest report visible."""
    key = (
        datetime.fromisoformat(results["created_utc"]).strftime("%Y%m%dT%H%M%S%fZ")
        + "-"
        + results["case"]
    )
    save(root / "results.json", results)
    summary = compact(results)
    save(root / "summary.json", summary)
    save(root / "sources.lock.json", read(LOCK))
    if "catalog" in results:
        for file in sorted(INPUTS.glob("*-scl.tif")) + [INPUTS / "records.json"]:
            check(
                digest(file) == read(LOCK)["files"][COLLECTION + "/" + file.name],
                "数据来源校验失败",
            )
            (root / "port" / file.name).write_bytes(file.read_bytes())
    for filename in ("noaa-hourly.json", "noaa-predictions.json"):
        if "water" in results:
            (root / "water" / filename).write_bytes((INPUTS / filename).read_bytes())
    save(
        root / "checksums.json",
        {p.relative_to(root).as_posix(): digest(p) for p in sorted(root.rglob("*")) if p.is_file()},
    )
    whole = results["case"] == "all"
    if whole:
        from .report import render

        archive = bundle(root)
        html = render(root, results, archive).encode()
        (root / "report.html").write_bytes(html)
        (root / "evidence.zip").write_bytes(archive)
    destination = ART / "runs" / key
    root.rename(destination)
    if whole:
        atomic_write(ART / "evidence.zip", archive)
        save(
            ART / "latest.json",
            {
                "run": key,
                "summary": summary,
                "sha256_html": digest(html),
                "sha256_zip": digest(archive),
                "sha256_results": digest(destination / "results.json"),
            },
        )
        atomic_write(REPORT, html)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--example", choices=CHOICES, default="all")
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--agent", action="store_true")
    parser.add_argument("--require-vision", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    from . import task_records

    check(not (args.agent and args.prepare), "Agent 无权准备或写入目录")
    if args.prepare:
        bootstrap()
    stamp = datetime.now(timezone.utc)
    receipt = task_records.begin(stamp, args.example, agent=args.agent)
    try:
        parent = None if args.agent else ART / "runs"
        if parent:
            parent.mkdir(exist_ok=True, parents=True)
        with TemporaryDirectory(prefix=".run-", dir=parent) as tmp:
            root = Path(tmp) / "result"
            root.mkdir()
            results = execute(root, args.example, agent=args.agent, stamp=stamp)
            if args.require_vision and "change" in results:
                check(results["change"]["visual"]["validated"], "视觉比较未成功，保留此前有效报告")
            destination = root if args.agent else publish(root, results)
            task_records.export(destination, results, receipt)
    except BaseException as exc:
        task_records.finish(
            receipt,
            "failed",
            completed=datetime.now(timezone.utc).isoformat(),
            error=type(exc).__name__,
        )
        raise
    if args.agent:
        summary = {**compact(results), "task_batch": receipt["batch"]}
        print(json.dumps(summary, ensure_ascii=False, separators=(",", ":"), allow_nan=False))
        return
    print(json.dumps(compact(results), ensure_ascii=False, indent=2, allow_nan=False))
    print("本次输出", destination)
    if args.example == "all":
        print("报告", REPORT)
        print("网页 http://127.0.0.1:13102/tasks")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, subprocess.SubprocessError, OSError) as exc:
        print("案例运行失败", type(exc).__name__, str(exc)[:280], file=sys.stderr)
        sys.exit(1)
