"""Register only the pinned local windows. Subsequent reads go through MCP and the media API."""

import asyncio
import os
from contextlib import contextmanager
from datetime import datetime
from io import BytesIO
from time import monotonic

import httpx
from geonemo.client import CatalogIngestRequest, GeoNeMoClient
from PIL import Image

from geoext import reports
from geoext.platform import copy_verified
from geoext.settings import API, PLATFORM, save

from . import ART, COLLECTION, MEDIA, check, digest, verify_source_files


@contextmanager
def services():
    with (
        httpx.Client(trust_env=False, timeout=45, follow_redirects=False) as http,
        GeoNeMoClient(API, project_id="default", client=http, timeout=45) as api,
    ):
        yield api


def record(rec):
    west, south, east, north = rec["bbox"]
    optical = rec["modality"] == "eo"
    asset = {
        "id": rec["asset"],
        "label": "B04 / B03 / B02" if optical else "VV RTC",
        "roles": ["preview", "inspection", "download"],
        "relative_path": rec["file"],
        "media_type": "image/tiff",
        "byte_size": rec["size"],
        "sha256": rec["sha256"],
        "resolution_m": rec["resolution_m"],
    }
    if not optical:
        asset["polarization"] = "VV"
    return {
        "id": rec["id"],
        "acquired_at": rec["acquired_at"],
        "text": (
            "Port of Los Angeles Sentinel-2 optical L2A RGB window"
            if optical
            else "Port of Los Angeles Sentinel-1 radar VV RTC window"
        ),
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [[west, south], [east, south], [east, north], [west, north], [west, south]]
            ],
        },
        "metadata": {
            "platform": rec["sensor"],
            "sensor": rec["sensor"],
            "modality": rec["modality"],
            "product": rec["product"],
            "product_name": rec["source"],
            "window_sha256": rec["sha256"],
            "local_window": True,
            "bands": ",".join(rec["bands"]),
            "resolution_m": rec["resolution_m"],
        },
        "media": {
            "contract_version": "2.0",
            "product_root": COLLECTION,
            "assets": [asset],
            "default_inspection_asset_id": asset["id"],
            "preview_asset_id": asset["id"],
        },
    }


def register():
    records = verify_source_files()["records"]
    for row in records:
        if os.path.basename(row["file"]) != row["file"]:
            raise ValueError("Invalid example filename")
        copy_verified(
            MEDIA / row["file"], PLATFORM / "data/media" / COLLECTION / row["file"], row["sha256"]
        )
    body = CatalogIngestRequest(collection=COLLECTION, records=tuple(record(x) for x in records))
    with services() as api:
        existing = {c.name for c in api.catalog.list_collections()}
        if COLLECTION in existing:
            for info in records:
                found = api.catalog.get_record(COLLECTION, info["id"])
                check(
                    found
                    and found.metadata.get("window_sha256") == info["sha256"]
                    and found.geometry == record(info)["geometry"]
                    and found.metadata.get("product_name") == info["source"],
                    "已有同名目录，来源不一致，不覆盖",
                )
            print("复用已核验的本机目录", COLLECTION, flush=True)
        else:
            receipt = api.catalog.ingest(
                body, idempotency_key=COLLECTION + "-los-angeles-202610-v1"
            )
            check(set(receipt.record_ids or ()) == {x["id"] for x in records}, "入库回执不完整")
            print(
                "GeoNeMo",
                COLLECTION,
                "accepted",
                receipt.accepted,
                "persisted",
                receipt.persisted,
                "duplicate",
                receipt.duplicate,
                flush=True,
            )
            ART.mkdir(parents=True, exist_ok=True)
            save(ART / "catalog-receipt.json", receipt.model_dump(mode="json"))
        for rec in records:
            info = api.media.inspect(COLLECTION, rec["id"], asset=rec["asset"])
            print(
                rec["id"],
                info.contract_version,
                info.selected_asset_id,
                info.georeferencing.method,
                info.width,
                info.height,
                flush=True,
            )


async def discover(rows):
    trace, hits = [], {}
    expected = {x["id"]: x for x in rows}
    box = [-118.262, 33.757, -118.247, 33.770]
    async with reports.readonly() as session:

        async def call(tool, **params):
            check(
                tool in {"catalog_list_collections", "catalog_search", "catalog_get_record"},
                "仅允许读取示例目录",
            )
            start = monotonic()
            data = await reports.call(session, tool, **params)
            trace.append(
                {
                    "tool": tool,
                    "ms": round((monotonic() - start) * 1000, 1),
                    "count": len(data["items"]) if "items" in data else 1,
                }
            )
            return data

        info = await call("catalog_list_collections")
        check(
            any(x["name"] == COLLECTION and x["status"] == "ready" for x in info["items"]),
            "未找到已就绪的示例目录",
        )
        cursor, seen = None, set()
        while True:
            kwargs = {"cursor": cursor} if cursor is not None else {}
            page = await call("catalog_search", collection=COLLECTION, bbox=box, limit=2, **kwargs)
            check(
                not page.get("warnings") and not page.get("partial") and page["total"] == len(rows),
                "目录响应不完整",
            )
            for hit in page["items"]:
                rid = hit["id"]
                check(
                    rid in expected and rid not in hits and hit["collection"] == COLLECTION,
                    "示例目录包含额外或重复的候选",
                )
                rec = await call("catalog_get_record", collection=COLLECTION, record_id=rid)
                metadata = rec["metadata"]
                original = expected[rid]
                check(
                    rec["id"] == rid
                    and rec["collection"] == COLLECTION
                    and rec["geometry"] == record(original)["geometry"]
                    and metadata.get("window_sha256") == original["sha256"]
                    and metadata.get("product_name") == original["source"]
                    and all(
                        metadata.get(k) == original[k] for k in ("sensor", "modality", "product")
                    )
                    and datetime.fromisoformat(metadata["acquired_start"])
                    == datetime.fromisoformat(original["acquired_at"]),
                    "目录身份、产品或采集时间不一致",
                )
                hits[rid] = dict(
                    collection=COLLECTION,
                    record_id=rid,
                    geometry=rec["geometry"],
                    **{k: metadata[k] for k in ("modality", "sensor", "product")},
                )
            cursor = page["next_cursor"]
            if cursor is None:
                check(not page.get("has_more"), "目录游标不完整")
                break
            check(cursor not in seen and len(seen) < 4, "目录游标异常")
            seen.add(cursor)
    check(hits.keys() == expected.keys(), "目录缺少锁定的影像")
    return {
        "records": [hits[r["id"]] for r in rows],
        "mcp_calls": trace,
        "bbox": box,
        "collection": COLLECTION,
        "complete": True,
    }


def stage(directory, report=True):
    rows = verify_source_files()["records"]
    discovery = asyncio.run(discover(rows))
    sources, inspections = [], []
    directory.mkdir(exist_ok=True, parents=True)
    with services() as api:
        for r in rows:
            rid, asset = r["id"], r["asset"]
            info = api.media.inspect(COLLECTION, rid, asset=asset)
            (typed,) = [x for x in info.assets if x.id == asset]
            check(
                info.contract_version.startswith("2.")
                and info.selected_asset_id == asset
                and info.collection == COLLECTION
                and info.record_id == rid
                and info.georeferencing.method == "affine_crs"
                and info.crs == r["crs"]
                and [info.height, info.width] == r["shape"]
                and info.band_count == len(r["bands"])
                and typed.media_type == "image/tiff"
                and typed.resolution_m == 10
                and typed.byte_size == r["size"]
                and info.georeferencing.status == "supported"
                and (r["modality"] != "sar" or typed.polarization == "VV")
                and {"inspection", "preview"}.issubset(typed.roles),
                "媒体类型或地理参考不一致",
            )
            native = api.media.download(COLLECTION, rid, asset=asset, max_bytes=4 * 1024 * 1024)
            check(
                native.sha256 == r["sha256"] == digest(native.content)
                and native.byte_size == r["size"] == len(native.content)
                and native.media_type == "image/tiff"
                and native.asset_id == asset
                and native.media_role == "manifest"
                and native.georeferencing_method in (None, info.georeferencing.method),
                "媒体下载校验失败",
            )
            (directory / r["file"]).write_bytes(native.content)
            sources.append(
                {
                    "collection": COLLECTION,
                    "record_id": rid,
                    "asset_id": asset,
                    "media_contract_version": info.contract_version,
                    "media_type": native.media_type,
                    "media_role": native.media_role,
                    "georeferencing_method": info.georeferencing.method,
                    "file": r["file"],
                }
            )
            if report:
                preview = api.media.preview(
                    COLLECTION,
                    rid,
                    asset=asset,
                    max_width=128,
                    max_height=128,
                    bands=tuple(range(1, info.band_count + 1)),
                    stretch="percentile",
                    max_bytes=8 * 1024 * 1024,
                )
                check(
                    preview.asset_id == asset
                    and preview.media_type in ("image/png", "image/jpeg", "image/webp")
                    and preview.sha256 == digest(preview.content),
                    "预览未关联到选中的资产",
                )
                with Image.open(BytesIO(preview.content)) as image:
                    check(image.size == (128, 128), "预览尺寸异常")
                    image.load()
                    # The local model accepts in-memory PNG. Preserve the preview RGB pixels.
                    im = image.convert("RGB")
                    buf = BytesIO()
                    im.save(buf, format="PNG")
                    png = buf.getvalue()
                    check(Image.open(BytesIO(png)).tobytes() == im.tobytes(), "预览编码改变像素")
                (directory / f"{rid}.png").write_bytes(png)
                inspections.append(
                    {
                        "inspect": info.model_dump(mode="json"),
                        "sha256": native.sha256,
                        "preview_digest": preview.sha256,
                        "png_digest": digest(png),
                    }
                )
    save(
        directory / "lineage.json",
        {"discovery": discovery, "sources": sources, "inspections": inspections, "metadata": rows},
    )
    return rows, discovery, sources


if __name__ == "__main__":
    os.umask(0o077)
    register()
