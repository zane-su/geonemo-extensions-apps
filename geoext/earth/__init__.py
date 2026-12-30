"""Local, bounded Sentinel-2 pack services. No imports of inference dependencies here."""

import re
from functools import lru_cache

from geoext.lab import BASE, ROOT, read, sha
from geoext.scene import name_at, records

RUNS = BASE / "runs"
ONLINE = BASE / "online.json"
SKILLS = ROOT / "geoext/earth/skills"
DAYS = tuple(f"2026-10-{i:02}" for i in (4, 9, 14, 19, 24))
MODELS = {
    "sam": "SAM 2.1 Hiera Tiny",
    "sam3": "SAM 3",
    "dinov3": "DINOv3 ViT-L/16 SAT-493M",
    "olmoearth": "OlmoEarth v1.3 Base",
    "tessera": "TESSERA v2 Nano",
}
NAMES = tuple(MODELS)
RUN = r"ep_[0-9a-f]{32}"
TARGET = r"r[0-9]{1,5}_c[0-9]{1,5}"
PREFIX = "/v1/earth-packs"
ART = BASE.parent / "artifacts"


def site(row):
    return f"r{row['chip_row']}_c{row['chip_col']}"


@lru_cache(maxsize=1)
def sites():
    grouped = {}
    for r in records():
        grouped.setdefault(site(r), {})[r["sensing_time"][:10]] = r
    if len(grouped) != 182 or any(tuple(d) != DAYS for d in grouped.values()):
        raise ValueError("Unexpected Sentinel release")
    return grouped


def run_dir(uid):
    if (
        not isinstance(uid, str)
        or not re.fullmatch(RUN, uid)
        or RUNS.is_symlink()
        or (RUNS / uid).is_symlink()
    ):
        raise ValueError("无效的任务引用")
    return RUNS / uid


def task(uid):
    file = run_dir(uid) / "task.json"
    if file.is_symlink() or not file.is_file():
        raise ValueError("找不到任务")
    row = read(file)
    if row["id"] != uid or row["kind"] not in (*NAMES, "benchmark"):
        raise ValueError("无效的任务记录")
    return row


def artifact(row, name):
    if (
        not re.fullmatch(r"[a-z0-9-]+\.(png|npz|json|geojson|md)", name)
        or row["status"] != "succeeded"
    ):
        raise ValueError("结果尚不可用")
    p = run_dir(row["id"]) / name
    digest = row["earth"]["files"].get(name)
    if not digest or p.is_symlink() or not p.is_file() or sha(p) != digest:
        raise ValueError("结果校验失败")
    return p


def proposals(location):
    evidence = read(ART / "scene-search/evidence.json")
    result = {}
    for day, r in sites()[location].items():
        key = day + "/" + name_at(r["chip_row"], r["chip_col"])
        boxes = [
            p["box"]
            for p in evidence["scenes"][key]["isolated"]
            if p["support"] >= 4 and not p["cross_border"]
        ]
        if len(boxes) == 1:
            result[day] = boxes[0]
    return result


def register_online(registry, name):
    from geonemo.client.discovery import ServiceCapability

    def router():
        from .api import pack_router

        return pack_router(name)

    def capability(runtime):
        return ServiceCapability(
            name="earth_" + name,
            available=RUNS.is_dir() and ONLINE.is_file(),
            description=MODELS[name] + " · local Sentinel-2, CPU",
            routes=(PREFIX + "/" + name + "/runs", PREFIX + "/runs/{run_id}", PREFIX + "/sites"),
        )

    registry.add_router(72, router)
    registry.add_capability(72, capability)
    from .registration import common

    if not any(f is common for _, f in registry.routers):
        registry.add_router(71, common)

        def sample_capability(runtime):
            from geoext.samples import active

            return ServiceCapability(
                name="sample_registry",
                available=bool(active()),
                description="Local versioned datasets, retrieval, screening and mask evaluation",
                routes=tuple(
                    PREFIX + p
                    for p in (
                        "/datasets",
                        "/samples/search",
                        "/samples/profile",
                        "/sample_quality/runs",
                        "/sample_rank/runs",
                        "/sample_screen/runs",
                        "/sample_segment/runs",
                        "/sample_water/runs",
                    )
                ),
            )

        registry.add_capability(71, sample_capability)
