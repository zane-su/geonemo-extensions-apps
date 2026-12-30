"""Collect aggregate metrics from a completed local test run. Does not publish anything."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "local/geo"
ART = BASE / "artifacts"
LAB = BASE / "lab"
REG = LAB / "registry"
OUT = ROOT / "output"
DATASETS = ("eurosat", "levir", "flood", "floodplus", "pastis", "cloudsen")
SOURCES = ("geoext", "amdflow", "pi", "piweb", "tests")
FILES = (
    "examples/demo_rgb.py",
    "appctl.py",
    "qwenpi.py",
    "qwen4.py",
    "scripts/check.sh",
    "scripts/bootstrap.sh",
)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def pick(data, names):
    return {key: data[key] for key in names.split()}


def numbers(item):
    require(
        all(type(v) in (bool, int, float) or v is None for v in item.values()),
        "Expected scalar metrics",
    )
    return item


def identity(entries):
    """Use the exact bytes of the runtime, its Skill files, lockfiles and test drivers."""
    files = {
        name: hashlib.sha256(blob).hexdigest()
        for name, blob in entries
        if name in FILES or name.split("/")[0] in SOURCES
    }
    require(all(name in files for name in FILES), "Missing runtime source")
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def runtime():
    paths = [ROOT / f for f in FILES]
    for d in SOURCES:
        paths.extend(
            f
            for f in (ROOT / d).rglob("*")
            if f.is_file() and "__pycache__" not in f.parts and f.suffix != ".pyc"
        )
    return identity((p.relative_to(ROOT).as_posix(), p.read_bytes()) for p in paths)


def datasets(reference):
    active = read(REG / "active.json")
    expected = read(reference) if reference else None
    rows = {}
    for key in DATASETS:
        digest = active[key]
        require(re.fullmatch(r"[0-9a-f]{64}", digest), "Invalid sample version")
        item = read(REG / key / digest / "manifest.json")
        row = dict(version=digest, **numbers(pick(item, "size labeled")))
        if expected is not None:
            require(expected[key] == digest, "Different rebuild for " + key)
            row["rebuild_matched"] = True
        if "timeseries" in item:
            meta = item["timeseries"]
            row.update(sites=meta["sites"], observations=numbers(meta["observations"]))
        receipts = (REG / "receipts").glob(f"bench-{key}-{digest[:12]}-*.json")
        ids = [i for path in receipts for i in read(path)["record_ids"]]
        if ids:
            require(len(ids) == len(set(ids)) == row["size"], "Incomplete active receipts")
            row["catalog_receipts"] = len(ids)
        rows[key] = row
    return rows


def acceptance(group):
    data = read(ART / f"accept-{group}.json")
    jobs = data["jobs"]
    order = {row["id"]: i for i, row in enumerate(jobs, 1)}
    result = []
    for job in jobs:
        require(job["evidence"] is True, "Missing task evidence")
        row = pick(job, "name model frames elapsed metric")
        row["parents"] = [order[uid] for uid in job["parents"]]
        for name in ("shape", "nonempty", "gallery"):
            if name in job:
                row[name] = job[name]
        if "stats" in job:
            row["stats"] = numbers(job["stats"])
        result.append(row)
    return dict(tools=data["tools"], skills=data["skills"], jobs=result)


def pi(backend):
    report = read(ART / f"pi-check-{backend}.json")
    result = pick(
        report, "parents_match read_only_no_new_jobs all_calls_succeeded followup_named_inputs"
    )
    require(all(type(v) is bool for v in result.values()), "Invalid Pi checks")
    result["sample_count"] = len(report["samples"])
    result["turns"] = []
    for turn in report["turns"]:
        tools = [pick(t, "name ok") for t in turn["tools"]]
        require(all(re.fullmatch("[a-z0-9_]+", t["name"]) for t in tools), "Invalid tool")
        result["turns"].append(
            dict(
                tools=tools,
                read_only=turn["read_only"],
                **numbers(pick(turn["metrics"], "ms rounds")),
            )
        )
    return result


def cases():
    s = read(ART / "amd-examples-v1/latest.json")["summary"]
    require(s["case"] == "all" and s["verified"], "Run all three cases first")
    change, match, water = s["change"], s["match"], s["water"]
    return dict(
        change_fixture=numbers(change["official_synthetic"]),
        change_real=numbers(
            pick(change["real_sentinel2"], "threshold observable changed pct_of_observable area_m2")
        ),
        vision_available=change["qwen4_vision"]["available"],
        match_catalog_iou=match["official_catalog"]["bbox_iou"],
        match_mask_iou=match["separate_reconstructed_mask_example"]["valid_iou"],
        match_real=pick(
            match["real_pair"], "gap bbox_iou valid_iou overlap union valid_common_km2"
        ),
        water_fixture_z=water["official_synthetic"]["z"],
        water_9410660=pick(
            water["real_NOAA_9410660"]["height"], "value_m mean_m samples sample_sd_m z"
        ),
    )


def pixels():
    summary = read(OUT / "geo-multisensor/pixel-replay.json")
    result = numbers(pick(summary, "jobs cubes layers sites store_bytes"))
    result["trials"] = [
        dict(
            pack=t["space"]["pack"],
            mode=t["space"]["mode"],
            **numbers(
                pick(
                    t,
                    "reference_pixels replay_max_abs candidates top4_block_recall_at_10 fp16_gallery_recall_at_10 fp16_gallery_max_error",
                )
            ),
        )
        for t in summary["trials"]
    ]
    return result


def lab():
    folder = LAB / "results"
    olmo = read(folder / "olmoearth-replay.json")["results"]
    return dict(
        sam3_island=pick(
            read(folder / "sam3.json")["summary"], "mask_pixels mean_rule_iou text_instances"
        ),
        olmo_mean_rule_iou={
            k: numbers({b: x["mean"] for b, x in v.items()}) for k, v in olmo.items()
        },
        annual={
            k: numbers(pick(read(folder / (k + ".json")), "dimensions common_pixels cosine"))
            for k in ("olmoearth", "tessera")
        },
    )


def maritime():
    sea = read(OUT / "maritime/summary.json")
    return [
        pick(
            x,
            "record_id sensor score_type total port clay_query table_verified all_source_pixels_verified elapsed_seconds peak_rss_gib",
        )
        for x in sea["scenes"]
    ]


def collect(args):
    core = read(ART / "core.json")
    scene = read(ART / "scene-search/showcase.json")["event"]["result"]
    require(scene["verified"] and scene["total"] == core["rows"], "Unverified imagery")
    groups = {
        row["topic"]: dict(reviewed=row["checked"], selected=len(row["items"]))
        for row in scene["groups"]
        if row["topic"] in ("港口", "小岛")
    }
    browser = read(ART / "browser-check.json")
    require(all(v is True for v in browser.values()), "Browser checks failed")
    summary = dict(
        upstream=core["upstream"],
        source_sha256=runtime(),
        scenes=dict(
            chips=core["rows"],
            **pick(read(ART / "basemap.json"), "verified max_pixel_error"),
            remoteclip=len(read(ART / "scene-search/ViT-B-32.json")["rows"]),
            dinov3=len(read(LAB / "results/dinov3-sat493m-longbeach.json")["rows"]),
            groups=groups,
        ),
        datasets=datasets(args.compare_registry),
        acceptance={g: acceptance(g) for g in ("packs", "samples", "pixels")},
        pixels=pixels(),
        lab=lab(),
        cases=cases(),
        maritime=maritime(),
        pi={k: pi(k) for k in ("lora", "fastflow")},
        browser=browser,
    )
    if args.coverage:
        h = read(args.coverage)
        entry = next(r for r in h["profiles"] if r["threshold"] == 0.9)
        summary["historical_replay"] = dict(
            threshold=0.9,
            chips_per_day=36,
            held_out=entry["held_out_total"],
            retained=numbers(
                {k: next(a["kept"] for a in v if a["k"] == 36) for k, v in entry["methods"].items()}
            ),
        )
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--compare-registry", type=Path, help="Second independently built active.json"
    )
    parser.add_argument("--coverage", type=Path, help="Optional historical harbor-coverage.json")
    args = parser.parse_args()
    os.umask(0o077)
    summary = json.dumps(collect(args), ensure_ascii=False, indent=2, allow_nan=False)
    require(
        not re.search(
            r"[/\\]|(?:ep_|eg_)[0-9a-f]{32}|https?:|[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",
            summary.replace("ViT-L/16", "ViT-L16"),
        ),
        "Unexpected path, URL or task ID in metrics",
    )
    path = OUT / "validation.json"
    require(path.resolve() == path, "Unexpected destination")
    path.write_text(summary + "\n", encoding="utf-8")
    print(
        "Aggregate metrics saved to output/validation.json. Review before copying to validation/."
    )


if __name__ == "__main__":
    main()
