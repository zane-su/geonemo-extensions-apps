"""Scoped, read-only Console exports for the three AMD example workflows."""

import os
import re
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from geoext.settings import save

from . import ART, REV, check, digest, read

ROOT = ART / "task-center"
NAMES = {"change": "双时相变化检测", "match": "光学与 SAR 匹配", "water": "水位异常分析"}
BATCH = re.compile(r"[0-9]{8}T[0-9]{12}Z-(?:all|change|water|match)")


def key(stamp, case):
    check(case in (*NAMES, "all"), "案例名称无效")
    return stamp.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + case


def directory(batch):
    check(BATCH.fullmatch(batch), "案例编号无效")
    folder = ROOT / batch
    check(folder.resolve() == folder, "案例记录目录不可使用软链接")
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    return folder


def begin(stamp, case, *, agent=False):
    batch = key(stamp, case)
    receipt = {
        "schema": 1,
        "batch": batch,
        "source": ("pi" if os.environ.get("EARTH_CLIENT") == "pi" else "qwen") if agent else "cli",
        "case": case,
        "created": stamp.isoformat(),
        "status": "running",
        "pid": os.getpid(),
    }
    save(directory(batch) / "receipt.json", receipt)
    return receipt


def finish(receipt, status, **fields):
    record = {k: v for k, v in receipt.items() if k != "pid"}
    record.update(status=status, **fields)
    save(directory(receipt["batch"]) / "receipt.json", record)


def export(root, results, receipt, *, archived=False):
    """Keep fixed-data reports and small previews only. No agent prompts, logs or raw inputs."""
    from . import report
    from .run import atomic_write, compact

    stamp = datetime.fromisoformat(results["created_utc"])
    batch = key(stamp, results["case"])
    check(results["revision"] == REV and receipt["batch"] == batch, "案例批次不一致")
    dest = directory(batch)
    summary = compact(results)
    renderers = {"change": report.change, "match": report.matching, "water": report.water}
    outputs = {}
    css = Path(__file__).with_name("report.css").read_text()

    def store(name, content):
        atomic_write(dest / name, content)
        return digest(content)

    combined = None
    if results["case"] == "all" and receipt["source"] == "cli":
        from .verify import check_contents

        report_path, archive = root / "report.html", root / "evidence.zip"
        check(
            report_path.resolve() == report_path and archive.resolve() == archive,
            "批次报告路径无效",
        )
        check_contents(root, archive)
        html = report_path.read_bytes()
        check(
            digest(archive).encode() in html and b"<script" not in html.lower(),
            "批次报告未绑定证据包",
        )
        combined = store("all.html", html)

    def single(name):
        body = renderers[name](root, results)
        html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <meta name="referrer" content="no-referrer">
        <title>{NAMES[name]} · {batch}</title><style>{css}</style></head>
        <body><header><div class="wrap"><div class="row">
        <b>GeoNeMo · {NAMES[name]}</b><span>{escape(batch)} · UTC</span></div></div></header>
        <main class="wrap">{body}</main><footer class="wrap">GeoNeMo {REV[:12]} ·
        数据来源为 Copernicus Sentinel（2026）及 NOAA CO-OPS。观测时间为 UTC。</footer></body></html>"""
        return store(name + ".html", html.encode())

    for name in NAMES if results["case"] == "all" else (results["case"],):
        info = {"report": combined or single(name), "preview": [], "metrics": summary[name]}
        if name == "water":
            info["series"] = [
                [float(row["v"]), float(row["prediction"])] for row in results[name]["hourly"]
            ]
            info["inputs"] = ["NOAA 9410660"]
        else:
            pair = results[name]["real"]
            ids = (
                [row["id"] for row in results["records"][:2]]
                if name == "change"
                else [pair["eo"], pair["sar"]]
            )
            info["inputs"] = ids
            if name == "change":
                info["vision"] = results[name]["visual"].get("model")
            for i, rid in enumerate(ids):
                check(re.fullmatch(r"s[12]-[a-z0-9-]+", rid), "无效的输入影像")
                data = (root / "port" / (rid + ".png")).read_bytes()
                info["preview"].append(store(f"{name}-{i}.png", data))
        outputs[name] = info
    finish(
        receipt,
        "succeeded",
        elapsed=results["elapsed_s"],
        revision=REV,
        outputs=outputs,
        combined=bool(combined),
        completed=None if archived else datetime.now(timezone.utc).isoformat(),
    )


def import_archives():
    """Index prior immutable runs without rewriting the originals or replacing latest.json."""
    for root in sorted((ART / "runs").iterdir()):
        if not BATCH.fullmatch(root.name) or root.resolve() != root:
            continue
        path = directory(root.name) / "receipt.json"
        if path.is_file() and read(path).get("status") == "succeeded":
            continue
        checks = read(root / "checksums.json")
        for name, checksum in checks.items():
            file = root / name
            check(
                file.resolve() == file and file.is_relative_to(root) and digest(file) == checksum,
                "案例归档校验失败",
            )
        check("results.json" in checks, "案例归档缺失结果摘要")
        results = read(root / "results.json")
        stamp = datetime.fromisoformat(results["created_utc"])
        check(root.name == key(stamp, results["case"]), "归档标识不一致")
        receipt = {
            "schema": 1,
            "batch": root.name,
            "source": "cli",
            "case": results["case"],
            "created": stamp.isoformat(),
        }
        export(root, results, receipt, archived=True)
        print("Indexed", root.name)


if __name__ == "__main__":
    os.umask(0o077)
    import_archives()
