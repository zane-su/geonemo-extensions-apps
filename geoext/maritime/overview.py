"""Build the local, network-independent port review from verified product reports."""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from geoext.settings import save

from . import BASE, RECORDS, REVISION, check, current
from .export import (
    BOX,
    COL,
    HEIGHT,
    PATCH_SIDE,
    PER_SHEET,
    ROW,
    SHEET_COLS,
    SIZE,
    WIDTH,
    process,
    read,
    write_candidates,
)
from .render import OUT, digest


def scene(summary, rows):
    rid = summary["record_id"]
    work = current(rid)
    prefix = f"{rid}/{work.name}/"
    port = []
    index = 0
    for row in rows:
        if not row["in_port"]:
            continue
        has_pixel = row["source_column"] is not None
        port.append(
            dict(
                id=row["id"],
                lon=row["lon"],
                lat=row["lat"],
                score=row["confidence"],
                col=row["source_column"],
                row=row["source_row"],
                v=row["vessel_probability"],
                f=row["fishing_probability"],
                image=index if has_pixel else None,
                query=row["in_clay_query"],
            )
        )
        index += int(has_pixel)
    port.sort(key=lambda p: (-p["score"], p["id"]))
    check(len(port) == summary["port"], "Incomplete port points")
    if rid.startswith("s2"):
        check(
            sum(p["query"] for p in port) == summary["clay_query"],
            "Query outside the review bounds",
        )
    metrics = read(BASE / "runs" / work.name / "metrics.json")
    return dict(
        **summary,
        prefix=prefix,
        points=port,
        profile=metrics["profile"],
        checkpoint=metrics["checkpoint"],
    )


def generate(records):
    results = [process(r) for r in records]
    results.sort(key=lambda pair: pair[0]["acquired_at"])
    all_rows = [row for _, rows in results for row in rows]
    summaries = [s for s, _ in results]
    ids = {s["record_id"] for s in summaries}
    check(len(ids) == len(records), "Duplicate product")
    export_rows = [r for r in all_rows if r["in_port"]]
    write_candidates(all_rows, OUT)
    write_candidates(export_rows, OUT, "port")
    save(
        OUT / "summary.json",
        dict(
            revision=REVISION,
            box=list(BOX),
            count_semantics="retained_candidates",
            full_count=len(all_rows),
            port_count=len(export_rows),
            scenes=summaries,
        ),
    )
    fields = [k for k in summaries[0] if k not in ("limits", "port_box")]
    with (OUT / "summary.csv").open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(summaries)
    payload = dict(
        revision=REVISION,
        box=list(BOX),
        grid=[WIDTH, HEIGHT],
        patch=PATCH_SIDE,
        columns=SHEET_COLS,
        perSheet=PER_SHEET,
        query=[COL, ROW, SIZE],
        scenes=[scene(s, rows) for s, rows in results],
    )
    html = Path(__file__).with_name("review.html").read_text()
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    check(html.count("__MARITIME_DATA__") == 1, "Unexpected HTML template")
    with NamedTemporaryFile("w", encoding="utf-8", dir=OUT, delete=False) as f:
        f.write(html.replace("__MARITIME_DATA__", data))
        draft = Path(f.name)
    draft.replace(OUT / "index.html")
    paths = [
        OUT / name
        for name in (
            "index.html",
            "summary.json",
            "summary.csv",
            "port.csv",
            "port.geojson",
            "candidates.csv",
            "candidates.geojson",
        )
    ]
    for s in summaries:
        staging = OUT / s["record_id"] / s["run_id"]
        for directory in ("report", "review"):
            paths.extend(f for f in sorted((staging / directory).iterdir()) if f.is_file())
    with (OUT / "SHA256SUMS").open("w", encoding="ascii") as sums:
        for path in paths:
            sums.write(digest(path) + "  " + str(path.relative_to(OUT)) + "\n")
    print(
        "Verified and exported",
        len(summaries),
        "products",
        len(all_rows),
        "candidates",
        len(export_rows),
        "inside AOI",
        OUT / "index.html",
        flush=True,
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--available", action="store_true", help="Preview only the products rendered so far"
    )
    args = parser.parse_args()
    records = list(RECORDS)
    if args.available:
        records = [
            r
            for r in records
            if (BASE / "evidence" / r / "current.json").exists()
            and (current(r) / "proof.json").exists()
            and (OUT / r / current(r).name / "render-receipt.json").is_file()
        ]
    check(records, "There are no finished reports locally")
    generate(records)
