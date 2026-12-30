"""Quality metadata for registered chips. Quantities in percent, no label contents used for selection."""

from geoext.lab import check

RELEASE = "ocm4-rgnir-v1"
QUALITY = "sample_quality"
SCORE_FIELDS = {"optical": "clear_pct", "radar": "radar_valid_pct", "visual": "unclipped_pct"}
METRICS = {
    "min_cloud": "cloud_pct",
    "max_cloud": "cloud_pct",
    "max_shadow": "shadow_pct",
    "min_clear": "clear_pct",
    "min_valid": "valid_pct",
    "min_radar": "radar_valid_pct",
    "max_clipped": "clipped_pct",
    "min_sharpness": "sharpness",
}


def candidates(doc, filters, *, assessment=False):
    rows = doc["rows"]
    if assessment:
        rows = [r for r in rows if r["split"] != "test"]
    for k in ("split", "label", "region", "sample_id", "labeled", "scene"):
        term = filters.get(k)
        if term is not None:
            rows = [r for r in rows if r.get(k) == term]
    initial = len(rows)
    for k, metric in METRICS.items():
        value = filters.get(k)
        if value is not None:

            def meets(row, key=metric, bound=value, upper=k.startswith("max_")):
                measure = row.get("quality", {}).get(key)
                return measure is not None and (measure <= bound if upper else measure >= bound)

            rows = [r for r in rows if meets(r)]
    mode = filters.get("model") if assessment else filters.get("order_by")
    if mode:
        score = SCORE_FIELDS[mode]
        rows = [r for r in rows if r.get("quality", {}).get(score) is not None]
        if mode == "optical":
            rows = [r for r in rows if r["quality"].get("cloud_pct") is not None]
        if mode == "radar":
            rows = [r for r in rows if r["quality"][score] > 0]

        def rank(row):
            q = row["quality"]
            # Prefer spatial coverage. Never rank on ground truth, water content or achieved IoU.
            return (-q[score], q.get("cloud_pct", 0) if mode == "optical" else 0, row["sample_id"])

        rows = sorted(rows, key=rank)
    return rows, initial


def assess(doc, args):
    rows, total = candidates(doc, args, assessment=True)
    check(rows, "没有满足质量条件的样本，未放宽条件")
    chosen = rows[: args.get("limit", 12)]
    return {"samples": [r["sample_id"] for r in chosen], "examined": total, "eligible": len(rows)}
