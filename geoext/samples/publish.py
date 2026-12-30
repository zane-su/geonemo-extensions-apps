"""Add a new immutable version to GeoNeMo Catalog using the official local client."""

import argparse
import os

from geonemo.client import CatalogIngestRequest, CatalogSearchRequest
from pyproj import Transformer

from geoext.cases.catalog import services
from geoext.lab import check, save, sha
from geoext.settings import PLATFORM

DATA = PLATFORM / "data"

from . import STORE, active, asset, dataset


def collection(doc):
    return "bench-" + doc["dataset"] + "-" + doc["version"][:12]


def record(doc, row):
    key = collection(doc)
    uid = row["sample_id"]
    file = uid + ".png"
    attrs = {
        k: row[k]
        for k in (
            "name",
            "split",
            "label",
            "region",
            "scene",
            "date",
            "s1a_date",
            "s1d_date",
            "fold",
            "labeled",
            "crs",
            "width",
            "height",
        )
        if k in row
    }
    attrs.update(
        sample_id=uid,
        dataset=doc["dataset"],
        dataset_version=doc["version"],
        bands=", ".join(doc["bands"]),
        sample_sha256=doc["files"][uid + ".npz"],
        georeferenced="bounds" in row,
    )
    attrs.update({"quality_" + k: v for k, v in row.get("quality", {}).items() if v is not None})
    if doc.get("quality_method"):
        attrs["quality_method"] = doc["quality_method"]["method"]
    if "boxes_xyxy" in row:
        attrs["reference_boxes"] = len(row["boxes_xyxy"])
    geom = None
    if "bounds" in row:
        transform = Transformer.from_crs(row["crs"], 4326, always_xy=True)
        west, south, east, north = row["bounds"]
        ring = [
            list(transform.transform(x, y, errcheck=True))
            for x, y in [
                (west, south),
                (east, south),
                (east, north),
                (west, north),
                (west, south),
            ]
        ]
        check(all(-180 <= x <= 180 and -90 <= y <= 90 for x, y in ring), "Invalid bounds")
        geom = {"type": "Polygon", "coordinates": [ring]}
    source = asset(doc, file)
    media = {
        "contract_version": "2.0",
        "product_root": key,
        "default_inspection_asset_id": "rgb",
        "preview_asset_id": "rgb",
        "assets": [
            {
                "id": "rgb",
                "label": "RGB preview",
                "roles": ["preview", "inspection", "download"],
                "relative_path": file,
                "media_type": "image/png",
                "byte_size": source.stat().st_size,
                "sha256": doc["files"][file],
            }
        ],
    }
    return {
        "id": uid,
        "metadata": attrs,
        "text": " ".join(
            [
                doc["title"],
                uid,
                row["name"],
                row.get("label", ""),
                row.get("region", ""),
                row["split"],
            ]
        ),
        "geometry": geom,
        "media": media,
    }


def publish(api, d, check_only):
    key = collection(d)
    records = [record(d, r) for r in d["rows"]]
    root = DATA / "media" / key
    check(root.resolve() == root, "Unexpected media path")
    if not check_only:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for rec in records:
        file = rec["id"] + ".png"
        out = root / file
        if not check_only and not out.exists():
            with out.open("xb") as f:
                f.write(asset(d, file).read_bytes())
        check(not out.is_symlink() and sha(out) == d["files"][file], "Invalid preview")
    chunks = [records[i : i + 250] for i in range(0, len(records), 250)]
    existing = {c.name for c in api.catalog.list_collections()}
    found = set()
    if key in existing:
        cursor = None
        while True:
            page = api.catalog.search(
                CatalogSearchRequest(collection=key, limit=200, cursor=cursor)
            )
            found.update(r.id for r in page.items)
            cursor = page.next_cursor
            if not cursor:
                break
        check(
            found <= {r["id"] for r in records},
            "Unknown entries in existing collection",
        )
        for uid in found:
            r = api.catalog.get_record(key, uid)
            check(
                r.metadata.get("dataset_version") == d["version"]
                and r.metadata.get("sample_sha256") == d["files"][uid + ".npz"],
                "Existing collection differs",
            )
    for n, part in enumerate(chunks):
        if all(r["id"] in found for r in part):
            continue
        check(
            not check_only and not found.intersection(r["id"] for r in part),
            "Incomplete collection",
        )
        ack = api.catalog.ingest(
            CatalogIngestRequest(collection=key, records=tuple(part)),
            idempotency_key=f"{key}-batch-{n}",
        )
        check(
            set(ack.record_ids or []) == {r["id"] for r in part},
            "Incomplete GeoNeMo receipt",
        )
        save(STORE / "receipts" / (key + f"-{n}.json"), ack.model_dump(mode="json"))
    for rec in records:
        r = api.catalog.get_record(key, rec["id"])
        check(
            r.metadata["sample_sha256"] == rec["metadata"]["sample_sha256"]
            and (r.geometry is None) == (rec["geometry"] is None)
            and all(
                r.metadata.get(k) == v
                for k, v in rec["metadata"].items()
                if k.startswith("quality_")
            ),
            "GeoNeMo record mismatch",
        )
    first = api.media.inspect(key, records[0]["id"], asset="rgb")
    print(key, len(records), "records", first.width, first.height, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    parser.add_argument("keys", nargs="*")
    args = parser.parse_args()
    os.umask(0o077)
    with services() as api:
        for k in args.keys or active():
            publish(api, dataset(k), args.check)


if __name__ == "__main__":
    main()
