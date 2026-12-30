"""Read-only, hash-checked GeoNeMo media. No user paths or arbitrary proxies."""

import asyncio
import re
from pathlib import Path

from aiohttp import web

from geoext.cases import REPORT
from geoext.pilink.maritime_files import TOKEN, checked_file, recent_submissions
from geoext.previews import inventory
from geoext.scene import ART, read, sha
from geoext.settings import BASE, DATA

STATIC = Path(__file__).parent / "static"
CSP = "default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; sandbox allow-scripts allow-downloads; script-src 'unsafe-inline'"


def maps():
    path = BASE / "artifacts/basemap.json"
    if path.resolve() == path and path.is_file():
        d = read(path)
        if (
            d.get("verified") == 910
            and d.get("max_pixel_error") == 0
            and d.get("crs") == "EPSG:3857"
        ):
            return d["maps"]
    return []


def lookup(route, params):
    if route == "preview":
        key = (params["day"], params["name"])
        p = inventory()[key]
        if sha(p) == read(BASE / "artifacts/preview-sha256.json").get("/".join(key)):
            return p
    elif route == "map":
        name = params["name"]
        entry = next((m for m in maps() if m["day"] + ".webp" == name == m["file"]), None)
        p = DATA / "basemap" / name
        if entry and p.stat().st_size <= 8 * 1024**2 and sha(p) == entry["sha256"]:
            return p
    elif route == "examples":
        return REPORT
    elif route == "gallery":
        file = ART / "showcase.json"
        if file.stat().st_size <= 192 * 1024:
            return file
    elif route == "sea":
        name = params["name"] or "index.html"
        if re.fullmatch("view/" + TOKEN, name):
            if checked_file("queries/" + name[5:] + "/map.json"):
                return STATIC / "maritime.html"
        else:
            return checked_file(name)
    return None


async def serve(req):
    route = req.match_info.route.name
    try:
        if route == "sea" and req.match_info.get("name") == "jobs":
            return web.json_response({"jobs": recent_submissions()})
        p = await asyncio.to_thread(lookup, route, dict(req.match_info))
        if not p or not p.is_file() or p.resolve() != p:
            raise web.HTTPNotFound()
        out = web.FileResponse(p)
        if p.suffix == ".webp":
            out.content_type = "image/webp"
        if p.suffix in {".geojson", ".csv"}:
            out.headers["Content-Disposition"] = f'attachment; filename="{p.name}"'
        if p.suffix == ".html" and p.parent != STATIC:
            out.headers["Content-Security-Policy"] = CSP
        return out
    except (KeyError, OSError, TypeError, ValueError):
        raise web.HTTPNotFound(text="结果尚未生成或校验未通过") from None


def illustrations():
    """Resolve examples at request time. A fresh installation can have no historical jobs."""
    from geoext import samples

    images = {}
    for tag, key in [("quality", "floodplus"), ("catalog", "eurosat")]:
        try:
            doc = samples.dataset(key)
            rows = doc["rows"]
            if tag == "quality":
                rows = sorted(
                    (r for r in rows if r["labeled"]), key=lambda r: -r["quality"]["clear_pct"]
                )
            uid = rows[0]["sample_id"]
            if re.fullmatch(samples.SID, uid) and samples.asset(doc, uid + ".png").is_file():
                images[tag] = f"/image/sample/{doc['version']}/{uid}"
        except (OSError, KeyError, IndexError, TypeError, ValueError):
            continue
    images_for_tag = {
        "sam": ("2026-10-04", 6528, 9344),
        "dinov3": ("2026-10-14", 6528, 9344),
        "tessera": ("2026-10-09", 6400, 9216),
    }
    for tag, (day, y, x) in images_for_tag.items():
        name = f"r{y}_c{x}_s128.webp"
        if (day, name) in inventory():
            images[tag] = f"/preview/{day}/{name}"
    return images


async def capability(req):
    from geoext.pilink import EARTH, LOCAL, READ_TOOLS, SEA, SKILLS

    return web.json_response(
        {
            "groups": {
                "遥感模型与样本库": EARTH,
                "船舶检测": SEA,
                "场景、案例与实用工具": LOCAL,
                "原生只读 MCP": {f"mcp__core__{t}": t for t in READ_TOOLS},
                "任务与技能": {"task_list": "任务中心", "read_skill": "读取 Skill"},
            },
            "skills": list(SKILLS),
            "maps": maps(),
            "illustrations": await asyncio.to_thread(illustrations),
        }
    )


def register(app):
    for name, path in {
        "preview": "/preview/{day}/{name}",
        "map": "/mosaic/{name}",
        "examples": "/examples",
        "gallery": "/scene-result.json",
        "sea": "/maritime/{name:.*}",
    }.items():
        app.router.add_get(path, serve, name=name)
    app.router.add_get("/api/capabilities", capability)
