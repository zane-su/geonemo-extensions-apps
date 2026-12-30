"""Replay the archive produced by python3 -B appctl.py examples --example all."""

from __future__ import annotations

import copy
import json
import math
import shutil
from zipfile import ZipFile

import pytest
import rasterio as rio

from . import ART, INPUTS, LOCK, digest, fixtures, measure, read, run, verify, vision


@pytest.fixture(scope="module")
def root():
    return ART / "runs" / read(ART / "latest.json")["run"]


def test_exact_reconstruction():
    refs = fixtures.expected()
    rebuilt = fixtures.reconstruct()
    assert len(refs) == 4
    assert {name: digest(value) for name, value in rebuilt.items()} == refs
    for name, content in rebuilt.items():
        assert fixtures.verified(name, refs[name]) == content


def test_fixture_checksum_and_name():
    with pytest.raises(ValueError, match="SHA-256"):
        fixtures.verified("overlap-a.tif", "0" * 64)
    with pytest.raises(ValueError, match="文件名"):
        fixtures.verified("../overlap-a.tif", "0" * 64)


def test_reference_and_live_metrics(root):
    result = read(root / "results.json")
    c = result["change"]
    assert c["official"]["result"] == measure.examples(measure.CHANGE)[2]
    assert c["official"]["result"]["data"]["measurement"]["changed_pixels"] == 211
    assert all(c["official"]["source_bytes_equal"]) and c["official"]["png_hashes_match"]
    assert c["real"]["data"]["quality"]["observable_pixels"] == 13506
    assert c["real"]["data"]["measurement"]["changed_pixels"] == 205
    assert len(c["real"]["data"]["regions"]) == 12 and not c["real"]["truncated"]
    m = result["match"]
    assert m["official"]["masks"] == measure.examples(measure.SEARCH)[-1]
    assert all(m["official"]["source_bytes_equal"])
    assert m["real"]["eo"] == "s2-20261014-r6272-c8320"
    assert m["real"]["sar"] == "s1-20261014-1352-vv"
    assert math.isclose(m["real"]["gap_seconds"], 17571.777889)
    assert math.isclose(m["real"]["masks"]["data"]["valid_mask_iou"], 13657 / 14777)
    w = result["water"]
    assert w["official"] == measure.examples(measure.WATER)[1]
    assert w["official"]["data"]["assessments"]["water_level"]["status"] == "deviates"
    assert not w["gkb_written"]
    for row in w["real"]["data"]["assessments"].values():
        assert row["status"] == "within_baseline" and row["samples"] == 30
        assert all("2026-10-14" not in k for k in row["sample_artifact_ids"])


def test_reject_two_eo_records(root):
    records = read(root / "port/lineage.json")["discovery"]["records"]
    wrong = {"data": {"sets": [{"records": records[:2]}]}}
    with pytest.raises(ValueError, match="雷达"):
        measure.verify_pairs(wrong, records)
    mixed = copy.deepcopy(records)
    mixed[1]["modality"], mixed[2]["modality"] = "sar", "eo"
    with pytest.raises(ValueError, match="雷达"):
        measure.verify_pairs({"data": {"sets": [{"records": mixed[1:]}]}}, mixed)


@pytest.mark.parametrize("field", ["date", "flag", "non_finite", "missing", "station"])
def test_reject_incompatible_baseline(field):
    doc = read(INPUTS / "noaa-hourly.json")
    forecast = read(INPUTS / "noaa-predictions.json")
    if field == "date":
        forecast["predictions"][18]["t"] = doc["data"][19]["t"]
    elif field == "flag":
        doc["data"][18]["f"] = "0,1"
    elif field == "non_finite":
        doc["data"][18]["v"] = "nan"
    elif field == "missing":
        doc["data"].pop()
    else:
        doc["metadata"]["id"] = "0000000"
    with pytest.raises(ValueError):
        measure.co_temporal_levels(doc, forecast)


def test_insufficient_and_incomplete_baselines(tmp_path):
    payload = measure.examples(measure.WATER)[0]
    payload["history"] = payload["history"][:2]
    out = measure.invoke("level", payload, tmp_path, "short")
    assert out["data"]["assessments"]["water_level"]["status"] == "insufficient_baseline"
    payload["history_complete"] = False
    out = measure.invoke("level", payload, tmp_path, "partial")
    assert out["data"]["assessments"]["water_level"]["status"] == "incomplete_baseline"


def test_invalid_visual_reply():
    with pytest.raises(vision.ProviderError, match="重复"):
        json.loads('{"answer":"one","answer":"two"}', object_pairs_hook=vision.unique)
    assert digest(vision.SPEC) == vision.SPEC_HASH


def test_bad_preview_and_unavailable_model(root, tmp_path, monkeypatch):
    real = read(root / "port/port-change.json")
    shutil.copytree(root / "port", tmp_path / "port")
    port = tmp_path / "port"

    async def unavailable(*_):
        raise vision.ProviderError("private diagnostic")

    monkeypatch.setattr(vision, "ask", unavailable)
    v = vision.compare(port, real)
    assert not v["available"] and "reply" not in v
    assert "private diagnostic" not in (port / "vision.json").read_text()
    assert real == read(root / "port/port-change.json")
    day = real["data"]["after"]["record_id"]
    (port / (day + ".png")).write_bytes(b"changed")
    with pytest.raises(ValueError, match="摘要"):
        vision.compare(port, real)


def test_gis_layers(root):
    with rio.open(root / "gis/change.tif") as ds:
        values = ds.read(1)
        assert ds.crs.to_epsg() == 6933 and ds.nodata == 255
        assert int((values == 1).sum()) == 205
        assert int((values != 255).sum()) == 13506
    features = read(root / "gis/regions.geojson")["features"]
    assert len(features) == 12 and sum(f["properties"]["pixel_count"] for f in features) == 176
    with rio.open(root / "gis/overlap.tif") as ds:
        values = ds.read(1)
        assert int((values == 3).sum()) == 13657
        assert int((values == 2).sum()) == 1120


def test_unknown_request_rejected(tmp_path):
    with pytest.raises(ValueError, match="案例名称"):
        run.execute(tmp_path, "../../other", agent=True)
    assert not list(tmp_path.iterdir())


def test_archive_rejects_tampered_entry(root, tmp_path):
    archive = tmp_path / "different.zip"
    with ZipFile(archive, "w") as z:
        z.writestr("checksums.json", "{}")
    with pytest.raises(ValueError, match="条目"):
        verify.check_archive(root, archive)


def test_offline_replay():
    result = verify.verify()
    assert result["verified"] and not result["live_model_called"]
    assert result["checked_files"] >= len(read(LOCK)["files"])
    if not result["archived_vision_validated"]:
        with pytest.raises(ValueError, match="缺少视觉复核"):
            verify.verify(required=True)
