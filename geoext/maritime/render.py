"""Stage verified API media and run the upstream locked local visual-report script."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

import httpx
from geonemo.client.media import (
    MediaInspection,
    ProductManifest,
    ProductManifestPage,
    _record_base_path,
)
from geonemo.packs.maritime.client.vessel_detection import VesselDetectionRun

from geoext.settings import API, basic, save

from . import BASE, COLLECTION, RECORDS, ROOT, check, current
from .profile import renderer

OUT = ROOT / "output/maritime"
RENDER = BASE / "render-venv/bin/python"
LIBS = {"numpy": "2.3.2", "pillow": "13.0.0", "rasterio": "1.4.3"}


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def page_hash(page):
    data = json.dumps(
        page, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return hashlib.sha256(data.encode()).hexdigest()


def json_get(http, url, **params):
    res = http.get(url, params=params)
    res.raise_for_status()
    check(res.status_code == 200, "Expected complete JSON response")
    return res.json()


def read_inventory(http, url, staging, source):
    pages = []
    files = []
    next_cursor = None
    seen = set()
    header = None
    while True:
        params = {"limit": 100}
        if next_cursor is not None:
            params["cursor"] = next_cursor
        raw = json_get(http, url + "/product-manifest", **params)
        page = ProductManifestPage.model_validate(raw)
        stable = page.model_dump(exclude={"files", "next_cursor"})
        if header is None:
            header = stable
        check(header == stable and page.files, "Missing or inconsistent manifest")
        pages.append(raw)
        files.extend(page.files)
        next_cursor = page.next_cursor
        if not next_cursor:
            break
        check(next_cursor not in seen and len(files) < 4096, "Unsafe manifest cursor")
        seen.add(next_cursor)
    manifest = ProductManifest(**header, files=tuple(files))
    check(
        not any(
            getattr(manifest, k) != source[k]
            for k in ("collection", "record_id", "product_type", "inventory_sha256", "tree_sha256")
        )
        and manifest.canonical_safe_name == source["canonical_product_name"],
        "SAFE differs from result",
    )
    save(staging / "manifest-pages.json", pages)
    return manifest


def select(files, radar):
    def one(**required):
        matches = [f for f in files if all(getattr(f, k) == v for k, v in required.items())]
        check(
            len(matches) == 1 and matches[0].byte_size > 0,
            "Source selection failed " + repr(required),
        )
        return matches[0]

    if radar:
        return {
            "VV": one(role="measurement", polarization="VV", media_type="image/tiff"),
            "annotation": one(role="annotation", polarization="VV", media_type="application/xml"),
        }
    return {
        band: one(role="measurement", spectral_band=band, resolution_m=10, media_type="image/jp2")
        for band in ("B04", "B03", "B02")
    }


def fetch(http, url, staging, tag, asset, manifest):
    suffix = {"image/jp2": ".jp2", "application/xml": ".xml", "image/tiff": ".tif"}[
        asset.media_type
    ]
    file = staging / "sources" / (tag + suffix)
    receipt = staging / "sources" / (tag + "-download.json")
    expected = {
        "x-geonemo-media-role": "manifest",
        "x-geonemo-media-asset": asset.id,
        "x-geonemo-asset-sha256": asset.sha256,
        "x-geonemo-safe-inventory-sha256": manifest.inventory_sha256,
    }
    if not file.exists():
        with http.stream("GET", url + "/download", params={"asset": asset.id}) as r:
            r.raise_for_status()
            check(r.status_code == 200 and "content-range" not in r.headers, "Incomplete asset")
            headers = dict(r.headers)
            check(
                headers.get("content-type", "").split(";")[0] == asset.media_type,
                "Wrong media type",
            )
            check(all(headers.get(k) == v for k, v in expected.items()), "Wrong media headers")
            sha = hashlib.sha256()
            count = 0
            with NamedTemporaryFile(dir=file.parent, delete=False, prefix=".partial-") as handle:
                for data in r.iter_bytes(chunk_size=2**20):
                    count += len(data)
                    check(count <= asset.byte_size, "Oversize response")
                    sha.update(data)
                    handle.write(data)
                check(
                    count == asset.byte_size and sha.hexdigest() == asset.sha256,
                    "Download size or hash mismatch",
                )
                partial = Path(handle.name)
            save(
                receipt,
                dict(
                    asset=asset.id,
                    headers=headers,
                    sha256=sha.hexdigest(),
                    bytes=count,
                    inventory_sha256=manifest.inventory_sha256,
                ),
            )
            partial.replace(file)
    data = json.loads(receipt.read_text())
    check(
        not file.is_symlink()
        and file.stat().st_size == asset.byte_size
        and digest(file) == asset.sha256
        and all(data["headers"].get(k) == v for k, v in expected.items()),
        "Staged bytes differ",
    )
    return dict(asset_id=asset.id, file=str(file.relative_to(staging)), sha256=asset.sha256)


def stage(http, record, work, staging, pages):
    discovery = json_get(http, "/v1/discovery")
    capability = next(c for c in discovery["capabilities"] if c["name"] == "media")
    check(
        capability["available"]
        and {"inspect", "product-manifest", "download"}
        <= {r.split("/")[-1] for r in capability["routes"]},
        "Incomplete media capability",
    )
    save(staging / "discovery.json", discovery)
    status = json_get(http, "/v1/vessel-detection/runs/" + work.name)
    run = VesselDetectionRun.model_validate(status)
    check(
        run == VesselDetectionRun.model_validate_json((work / "status.json").read_bytes())
        and run.result_available
        and run.status.value == "succeeded",
        "Unexpected run state",
    )
    src = pages[0]["source"]
    check(
        src["collection"] == COLLECTION
        and src["record_id"] == record
        and run.source.record_id == record
        and run.source.collection == COLLECTION
        and pages[0]["run_id"] == run.id,
        "Mismatched record",
    )
    url = _record_base_path(COLLECTION, record)
    manifest = read_inventory(http, url, staging, src)
    radar = run.sensor.value == "sentinel-1"
    selected = select(manifest.files, radar)
    descriptors = []
    for tag, asset in selected.items():
        if tag == "annotation":
            continue
        inspect = json_get(http, url + "/inspect", asset=asset.id)
        meta = MediaInspection.model_validate(inspect)
        check(
            meta.collection == COLLECTION
            and meta.record_id == record
            and meta.selected_asset_id == asset.id
            and meta.byte_size == asset.byte_size
            and meta.georeferencing.status == "supported"
            and (radar or meta.georeferencing.method == "affine_crs"),
            "Inspection identity or georeferencing failed",
        )
        save(staging / "sources" / (tag + "-inspect.json"), inspect)
        descriptor = dict(
            band=tag,
            collection=COLLECTION,
            record_id=record,
            media_contract_version=manifest.contract_version,
            media_type=asset.media_type,
            media_role="source",
            georeferencing_method=meta.georeferencing.method,
            **fetch(http, url, staging, tag, asset, manifest),
        )
        if radar:
            descriptor["annotation"] = fetch(
                http, url, staging, "annotation", selected["annotation"], manifest
            )
        descriptors.append(descriptor)
        print(
            "Media verified",
            record,
            asset.id,
            asset.byte_size,
            meta.georeferencing.method,
            flush=True,
        )
    return descriptors


def verify(staging, pages):
    response = json.loads((staging / "render-receipt.json").read_text())["data"]
    path = staging / "report/manifest.json"
    check(response["manifest_sha256"] == digest(path), "Renderer manifest mismatch")
    manifest = json.loads(path.read_text())
    check(
        manifest == response["manifest"]
        and manifest["run_id"] == pages[0]["run_id"]
        and manifest["source"] == pages[0]["source"]
        and manifest["detector_provenance"] == pages[0]["provenance"]
        and manifest["result_page_sha256"] == [page_hash(page) for page in pages]
        and manifest["renderer_runtime"] == LIBS,
        "Rendering provenance mismatch",
    )
    counts = manifest["counts"]
    check(
        counts["table_candidates"] == counts["detector_total"] == pages[0]["total"]
        and counts["rendered_markers"] + counts["skipped_candidates"] == pages[0]["total"],
        "Partial candidate table",
    )
    files = set()
    for entry in manifest["artifacts"]:
        f = staging / entry["file"]
        check(
            f.resolve().parent == staging / "report"
            and not f.is_symlink()
            and digest(f) == entry["sha256"],
            "Artifact checksum mismatch",
        )
        files.add(f.name)
    check({"overview.png", "report.md", "report.html"} <= files, "Missing primary report")
    print("REPORT", manifest["run_id"], counts, staging / "report/report.html", flush=True)
    return manifest


def render(record, *, work=None, output=OUT):
    start = time.monotonic()
    work = current(record) if work is None else work
    proof = json.loads((work / "proof.json").read_text())
    check(proof["pages_sha256"] == digest(work / "pages.json"), "Result pages changed")
    pages = json.loads((work / "pages.json").read_text())
    staging = output / record / work.name
    check(staging.resolve() == staging, "Unexpected staging symlink")
    (staging / "sources").mkdir(mode=0o700, parents=True, exist_ok=True)
    if not (staging / "render-receipt.json").is_file():
        with httpx.Client(
            base_url=API,
            trust_env=False,
            follow_redirects=False,
            timeout=240,
            headers={"X-GeoNeMo-Project-Id": "default", "Accept-Encoding": "identity"},
        ) as http:
            bands = stage(http, record, work, staging, pages)
        payload = dict(result_pages=pages, bands=bands)
        save(staging / "render-input.json", payload)
        # The pinned S2 implementation requires an existing empty directory.
        # It rejects links and non-empty outputs. S1 accepts the same contract.
        report = staging / "report"
        check(not report.is_symlink(), "Unexpected report symlink")
        report.mkdir(mode=0o700, exist_ok=True)
        check(not any(report.iterdir()), "Existing report missing its successful render receipt")
        env = dict(basic(), GDAL_NUM_THREADS="1", OPJ_NUM_THREADS="1")
        result = subprocess.run(
            [
                RENDER,
                "-B",
                renderer(record[1]),
                "render",
                "--staging-dir",
                staging,
                "--output-dir",
                "report",
            ],
            env=env,
            input=json.dumps(payload).encode(),
            capture_output=True,
            timeout=1800,
        )
        (staging / "renderer.log").write_bytes(result.stderr)
        if result.returncode:
            raise RuntimeError(
                f"Renderer exit {result.returncode}: {result.stdout[:700]!r} {result.stderr[-800:]!r}"
            )
        save(staging / "render-receipt.json", json.loads(result.stdout))
        save(
            staging / "render-stats.json",
            dict(
                elapsed_seconds=round(time.monotonic() - start, 3),
                renderer_sha256=digest(renderer(record[1])),
            ),
        )
    return verify(staging, pages)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("records", nargs="*")
    args = parser.parse_args()
    for r in args.records or RECORDS:
        render(r)
