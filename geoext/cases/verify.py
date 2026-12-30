"""Recompute a published run on CPU without contacting the catalog, model or internet."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from jsonschema import Draft202012Validator

from . import (
    ART,
    LOCK,
    REPORT,
    REV,
    check,
    digest,
    measure,
    products,
    read,
    verify_source_files,
    vision,
)
from .run import compact


def check_contents(root, archive):
    """Check the exact files sealed by this run, including legacy archive layouts."""
    manifest = read(root / "checksums.json")
    with ZipFile(archive) as z:
        names = z.namelist()
        check(
            len(names) == len(set(names)) and set(names) == set(manifest) | {"checksums.json"},
            "证据包条目有重复或缺失",
        )
        check(z.read("checksums.json") == (root / "checksums.json").read_bytes(), "清单不一致")
        for rel, checksum in manifest.items():
            path = root / rel
            check(
                root in path.parents
                and path.resolve() == path
                and digest(path) == digest(z.read(rel)) == checksum,
                "输出或证据包有变化 " + rel,
            )
    return manifest


def check_archive(root, archive):
    manifest = check_contents(root, archive)
    for name, checksum in read(LOCK)["files"].items():
        record = Path(name).name
        folder = "water" if record.startswith("noaa-") else "port"
        check(manifest[folder + "/" + record] == checksum, "数据快照不符 " + record)
    return len(manifest)


def replay(root, tmp, results):
    port = tmp / "port"
    port.mkdir()
    lineage = read(root / "port" / "lineage.json")
    check(
        lineage["metadata"] == results["records"] == verify_source_files()["records"]
        and lineage["discovery"] == results["catalog"],
        "来源记录不匹配",
    )
    for row in lineage["metadata"]:
        (port / row["file"]).write_bytes((root / "port" / row["file"]).read_bytes())
    for name, func in (
        ("change", measure.official_change),
        ("match", measure.official_match),
        ("water", measure.water),
    ):
        path = tmp / name
        path.mkdir()
        data = func(path)
        expected = results[name] if name == "water" else results[name]["official"]
        check(data == expected, "官方示例与已归档结果不同 " + name)
    optical = measure.optical_change(port, lineage["sources"][:2])
    check(optical == results["change"]["real"], "双时相复算不一致")
    pair = measure.match_windows(
        port, lineage["metadata"], lineage["discovery"], lineage["sources"]
    )
    check(pair == results["match"]["real"], "光学与 SAR 复算不一致")
    v = results["change"]["visual"]
    if v["available"]:
        images = vision.evidence(root / "port", optical["data"])
        _, schema = vision.protocol()
        Draft202012Validator(schema).validate(v["reply"])
        check(
            v["validated"]
            and v["protocol_sha256"] == vision.SPEC_HASH
            and v["context"]["before_sha256"] == images[0].sha256
            and v["context"]["after_sha256"] == images[1].sha256
            and v["context"]["protocol_revision"]
            == v["reply"]["protocol_revision"]
            == vision.PROTOCOL,
            "视觉协议或图像绑定错误",
        )
    check(products.export(tmp, results) == results["products"], "GIS 成果重算不一致")
    for path in tmp.rglob("*"):
        if path.is_file():
            check(
                digest(path) == digest(root / path.relative_to(tmp)),
                "官方输入、返回或栅格与已归档文件不同 " + path.name,
            )


def verify(required=False):
    latest = read(ART / "latest.json")
    check(re.fullmatch(r"\d{8}T\d{12}Z-all", latest["run"]), "未知归档标识")
    root = ART / "runs" / latest["run"]
    check(
        root.resolve() == root
        and digest(REPORT) == digest(root / "report.html") == latest["sha256_html"]
        and digest(ART / "evidence.zip") == digest(root / "evidence.zip") == latest["sha256_zip"]
        and digest(root / "results.json") == latest["sha256_results"],
        "当前成果校验失败",
    )
    n = check_archive(root, ART / "evidence.zip")
    record = read(root / "results.json")
    check(
        record["revision"] == REV
        and record["lock_sha256"] == digest(LOCK)
        and read(root / "summary.json") == compact(record) == latest["summary"],
        "版本或指标摘要有差异",
    )
    check(not required or record["change"]["visual"]["validated"], "缺少视觉复核")
    with TemporaryDirectory(prefix="geonemo-check-") as work:
        replay(root, Path(work), record)
    return {
        "verified": True,
        "run": latest["run"],
        "checked_files": n,
        "sha256_zip": latest["sha256_zip"],
        "cpu_replay": "identical",
        "archived_vision_validated": record["change"]["visual"]["validated"],
        "live_model_called": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-vision", action="store_true")
    print(json.dumps(verify(parser.parse_args().require_vision), ensure_ascii=False, indent=2))
