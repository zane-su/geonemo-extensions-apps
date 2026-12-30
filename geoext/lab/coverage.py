"""Replay a fixed chip budget. Counts are detector outputs, not labeled vessels or time savings."""

import csv
from collections import defaultdict

import numpy as np

from geoext.scene import records
from geoext.settings import PLATFORM

from . import RESULTS, ROOT, check, read, save, sha
from .harbor import ANCHOR, HOME, MODEL_ID, key


def matrix(path, digest, n, dim):
    check(sha(path) == digest, "Vector digest mismatch")
    values = np.load(path, allow_pickle=False)
    check(
        values.shape == (n, dim)
        and np.isfinite(values).all()
        and np.allclose(np.linalg.norm(values, axis=1), 1, atol=2e-5),
        "Invalid vector matrix",
    )
    return values


def spaces(items):
    days = sorted({key(x)[0] for x in items})
    block = []
    for day in days:
        path = PLATFORM / "data/clay" / day
        doc = read(path.with_suffix(".json"))
        check(
            doc["recipe"]["rows_sha256"] == sha(HOME / "data/chips" / (day + ".json")),
            "Clay row index",
        )
        block.append(matrix(path.with_suffix(".npy"), doc["sha256"], 182, 1024))
    check([key(r)[0] for r in items] == [d for d in days for _ in range(182)], "Days out of order")
    result = {"clay": np.concatenate(block)}
    for name, path, receipt, dim in [
        (
            "remoteclip",
            HOME / "scene/ViT-B-32.npy",
            HOME / "artifacts/scene-search/ViT-B-32.json",
            512,
        ),
        ("dinov3", RESULTS / (MODEL_ID + ".npy"), RESULTS / (MODEL_ID + ".json"), 1024),
    ]:
        doc = read(receipt)
        check(doc["rows"] == [r["chip_id"] for r in items], name + " row index")
        result[name] = matrix(path, doc["sha256"], 910, dim)
    return result


def candidates(items):
    root = ROOT / "output/maritime"
    hashes = {line[66:]: line[:64] for line in (root / "SHA256SUMS").read_text().splitlines()}
    check(sha(root / "summary.json") == hashes["summary.json"], "Maritime summary changed")
    points = defaultdict(list)
    products = {key(x)[0]: x["product_uri"] for x in items}
    seen = set()
    for s in read(root / "summary.json")["scenes"]:
        if s["sensor"] != "sentinel-2":
            continue
        date = s["acquired_at"][:10]
        check(date not in seen and products[date] == s["product"], "Wrong Sentinel-2 product")
        seen.add(date)
        rel = s["record_id"] + "/" + s["run_id"] + "/review/candidates.csv"
        check(sha(root / rel) == hashes[rel], "Maritime candidates changed")
        with (root / rel).open(encoding="utf-8-sig") as f:
            rows = list(csv.DictReader(f))
        check(
            len(rows) == s["total"] and len({r["id"] for r in rows}) == s["total"],
            "Duplicate candidates",
        )
        for r in rows:
            check(
                r["run_id"] == s["run_id"]
                and r["product"] == s["product"]
                and r["score_type"] == "detector_score",
                "Wrong detection source",
            )
            x, y = int(r["source_column"]), int(r["source_row"])
            score = float(r["confidence"])
            check(np.isfinite(score), "Nonfinite candidate score")
            if score >= 0.5:
                points[date, y // 128 * 128, x // 128 * 128].append(
                    [x % 128, y % 128, score, r["uid"]]
                )
    check(seen == set(products), "Missing Sentinel-2 dates")
    check(
        len({key(r) for r in items}) == len(items)
        and all(
            r["chip_size"] == 128 and r["chip_row"] % 128 == r["chip_col"] % 128 == 0 for r in items
        ),
        "Duplicate or unaligned chip",
    )
    return [points[key(r)] for r in items]


def history_expectation(prior, current, k):
    """Rank locations by first-day count, averaging uniformly over ties at the cutoff."""
    bound = np.sort(prior)[-k]
    above = prior > bound
    equal = prior == bound
    return float(current[above].sum() + (k - int(above.sum())) * current[equal].mean())


def replay(counts, train, holdout, spaces_by_name, anchor):
    orders = {}
    rrf = np.zeros(len(counts))
    for name, vec in spaces_by_name.items():
        positive = vec[train[counts[train] > 0]].mean(axis=0)
        negative = vec[train[counts[train] == 0]].mean(axis=0)
        contrast = positive / np.linalg.norm(positive) - negative / np.linalg.norm(negative)
        for kind, direction in [("single", vec[anchor]), ("centroids", contrast)]:
            score = vec @ direction
            ranked = {d: idx[np.argsort(-score[idx], kind="stable")] for d, idx in holdout.items()}
            if kind == "centroids":
                for order in ranked.values():
                    rrf[order] += 1 / (60 + np.arange(1, len(order) + 1))
            orders[name + "_" + kind] = ranked
    orders["rrf"] = {d: idx[np.argsort(-rrf[idx], kind="stable")] for d, idx in holdout.items()}
    return orders


def run():
    items = records()
    keys = [key(r) for r in items]
    anchor = keys.index(ANCHOR)
    days = sorted({k[0] for k in keys})
    rows = {d: np.array([i for i, k in enumerate(keys) if k[0] == d]) for d in days}
    check(days[0] == ANCHOR[0] and all(len(r) == 182 for r in rows.values()), "Wrong grid")
    spaces_by_name = spaces(items)
    result = {"query": ANCHOR, "grid": "128 px, 182 windows/day", "days": days, "profiles": []}
    points = candidates(items)
    train = rows[days[0]]
    holdout = {d: rows[d] for d in days[1:]}
    places = [keys[i][1:] for i in train]
    check(
        all([keys[i][1:] for i in idx] == places for idx in holdout.values()),
        "Inconsistent geographies",
    )
    detail = {
        "chips": [
            {"key": k, "id": r["chip_id"], "points": p}
            for k, r, p in zip(keys, items, points, strict=True)
        ],
        "orders": {},
    }
    budgets = (18, 36, 91, 182)
    for threshold in (0.9, 0.5):
        counts = np.array([sum(p[2] >= threshold for p in group) for group in points])
        per_day = {day: int(counts[rows[day]].sum()) for day in days}
        total = sum(per_day[d] for d in days[1:])
        check(
            total > 0 and counts[anchor] > 0 and (counts[train] == 0).any(),
            "Missing reference candidates",
        )
        orders = replay(counts, train, holdout, spaces_by_name, anchor)
        detail["orders"][str(threshold)] = {
            name: {d: x.tolist() for d, x in ranked.items()} for name, ranked in orders.items()
        }
        methods = {}
        for name, ranked in orders.items():
            series = []
            for k in budgets:
                retained = {d: int(counts[order[:k]].sum()) for d, order in ranked.items()}
                n = sum(retained.values())
                series.append(
                    {
                        "k": k,
                        "kept": n,
                        "missed": total - n,
                        "fraction": n / total,
                        "per_date": retained,
                    }
                )
            check(series[-1]["kept"] == total, "Coverage error")
            methods[name] = series
        history = [
            {
                "k": k,
                "expected": sum(
                    history_expectation(counts[train], counts[idx], k) for idx in holdout.values()
                ),
            }
            for k in budgets
        ]
        result["profiles"].append(
            {
                "threshold": threshold,
                "all_per_day": per_day,
                "held_out_total": total,
                "first_day_positive_chips": int((counts[train] > 0).sum()),
                "methods": methods,
                "history_ties_expected": history,
            }
        )
        print(threshold, per_day, total, {k: v[1]["kept"] for k, v in methods.items()})
        print("first-day count", history)
    save(RESULTS / "harbor-order.json", detail)
    result["order_sha256"] = sha(RESULTS / "harbor-order.json")
    save(RESULTS / "harbor-coverage.json", result)
    return result


if __name__ == "__main__":
    run()
