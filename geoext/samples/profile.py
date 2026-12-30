"""Read a time series from a checksum-pinned snapshot. No inference, writes or external paths."""

import re
from datetime import date
from statistics import median

from geoext.earth import RUN, task
from geoext.lab import check, read

from . import SID, asset, dataset


def series_target(key, target, version):
    parent = None
    if target.startswith("ep_"):
        parent, _, rank = target.partition(":")
        check(re.fullmatch(RUN, parent) and rank.isdecimal(), "请选择上游结果中的一个排名")
        row = task(parent)
        e = row["earth"]
        check(
            row["status"] == "succeeded"
            and row["kind"] == "benchmark"
            and e["dataset"] == key
            and (not version or version == e["version"]),
            "上游集合或版本不符",
        )
        ids = e["selection"]
        check(1 <= int(rank) <= len(ids), "选集排名越界")
        target, version = ids[int(rank) - 1], e["version"]
    check(re.fullmatch(SID, target), "需要已登记的样本编号")
    d = dataset(key, version)
    item = next((r for r in d["rows"] if r["sample_id"] == target), None)
    check(item and item.get("series_file"), "样本不在此版本中或不含时序")
    return d, item, parent


def summarize(rows):
    out = {"count": len(rows)}
    if not rows:
        return out
    out.update(first=rows[0]["date"], last=rows[-1]["date"])
    for field in ("ndvi_median", "vv_db", "vh_db", "cloud_pct", "clear_pct"):
        valid = [r for r in rows if r.get(field) is not None]
        if valid:

            def point(fn):
                v = fn(valid, key=lambda x: x[field])
                return [v["date"], v[field]]

            out[field] = dict(
                n=len(valid),
                minimum=point(min),
                maximum=point(max),
                median=round(median(v[field] for v in valid), 6),
            )
    if "intersection" in rows[0]:
        union = sum(v["union"] for v in rows)
        out["pooled_cloud_iou"] = (
            round(sum(v["intersection"] for v in rows) / union, 6) if union else None
        )
    return out


def profile(
    dataset,
    target,
    version=None,
    sensor="all",
    start=None,
    end=None,
    min_clear=None,
    offset=0,
    limit=8,
):
    d, item, parent = series_target(dataset, target, version)
    data = read(asset(d, item["series_file"]))
    check(sensor == "all" or sensor in data, "样本不含指定传感器")
    first = date.fromisoformat(start) if start else date.min
    last = date.fromisoformat(end) if end else date.max
    check(first <= last, "时间范围无效")
    check(min_clear is None or sensor in ("all", "S2"), "可见地表比例仅适用于光学")
    results = {}
    extra = {}
    for name, records in data.items():
        if sensor not in ("all", name):
            continue
        rows = [
            r
            for r in records
            if first <= date.fromisoformat(r["date"]) <= last
            and (name != "S2" or min_clear is None or r["clear_pct"] >= min_clear)
        ]
        if name == "S2" and "S1A" in data:
            valid = [r for r in rows if r.get("ndvi_median") is not None]
            if valid:
                peak = max(valid, key=lambda r: r["ndvi_median"])
                extra["ndvi_peak_support"] = {
                    **peak,
                    "coverage_under_90": peak["clear_pct"] < 90,
                }
        results[name] = {
            "summary": summarize(rows),
            "observations": rows[offset : offset + limit],
        }
    views = [
        {k: r[k] for k in ("sample_id", "date", "s1a_date", "s1d_date") if k in r}
        for r in d["rows"]
        if r["scene"] == item["scene"]
    ]
    if dataset == "cloudsen" and any(
        r["date"] == item["date"] for r in results["S2"]["observations"]
    ):
        import numpy as np

        with np.load(asset(d, item["sample_id"] + ".npz"), allow_pickle=False) as archive:
            valid = archive["cloud_mask"] != 255
            classes = ("clear_pct", "thick_pct", "thin_pct", "shadow_pct")
            extra["selected_class_percent"] = {
                name: {
                    k: round(float((a == i).mean()) * 100, 6) if a.size else None
                    for i, k in enumerate(classes)
                }
                for name, a in (
                    ("OCM", archive["cloud_mask"][valid]),
                    ("CM1", archive["expert_cloud"][valid]),
                )
            }
    return dict(
        **extra,
        dataset=dataset,
        version=d["version"],
        sample_id=item["sample_id"],
        parent=parent,
        scene=item["scene"],
        split=item["split"],
        region=item["region"],
        selected_date=item["date"],
        views=views,
        start=start,
        end=end,
        min_clear_s2=min_clear,
        offset=offset,
        limit=limit,
        series=results,
        source_counts={s: len(v) for s, v in data.items()},
        notes=(
            "source_counts 为未筛选期数，summary.count 是通过筛选的期数。峰值日期的覆盖率必须读 ndvi_peak_support.clear_pct。NDVI 为每期 OCM 晴空正值像元的中位数，S1A 升轨、S1D 降轨为全图 VV/VH 中位数 dB，按各自实际日期。"
            if "S1A" in data
            else "云量为厚云加薄云。OCM 与专家 CM1 均限有效光学区，空并集 IoU 为空。"
        ),
    )
