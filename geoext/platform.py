"""Read a bounded production snapshot and use the platform's public API contracts."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

from .settings import BASE, CORE, CPU, LOCAL, PLATFORM, PY, REV, ROOT, SRC, UV, save


def validate_core():
    if CORE == ROOT or CORE in ROOT.parents or ROOT in CORE.parents:
        raise ValueError("Use two separate checkouts")
    if LOCAL.is_symlink() or BASE.is_symlink() or not (CORE / "geoctl.py").is_file():
        raise ValueError("Check the configured geonemo-amd-cpu workspace")
    commit = subprocess.check_output(["git", "-C", SRC, "rev-parse", "HEAD"], text=True).strip()
    if (
        commit != REV
        or subprocess.run(["git", "-C", SRC, "diff", "--quiet", "HEAD", "--"]).returncode
    ):
        raise ValueError("Expected the unmodified pinned GeoNeMo checkout")
    for path in (CPU, PY, UV):
        if not path.is_file():
            raise FileNotFoundError("Run the CPU and services bootstraps in geonemo-amd-cpu first")
    return commit


def digest(file):
    with file.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def copy_verified(source, dest, sha=None):
    if source.resolve() != source or not source.is_file() or dest.resolve() != dest:
        raise ValueError("Expected regular input and output paths")
    expected = digest(source)
    if sha and sha != expected:
        raise ValueError(f"Input digest mismatch: {source.name}")
    if dest.exists():
        if digest(dest) != expected:
            raise ValueError(f"Published file changed. Use a fresh workspace for {dest.name}")
        return expected
    dest.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=dest.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            with source.open("rb") as stream:
                shutil.copyfileobj(stream, f, 1024**2)
            f.flush()
            if digest(tmp) != expected:
                raise ValueError("Source changed while copying")
            os.link(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    return expected


def stage():
    """Copy only the five-date products required by the extensions. Never copy databases."""
    validate_core()
    from .previews import verify
    from .scene import name_at, records

    os.umask(0o077)
    art = PLATFORM / "artifacts"
    target = BASE / "artifacts"
    raster = json.loads((art / "raster.json").read_text())
    if [s["day"] for s in raster["scenes"]] != [f"2026-10-{d:02}" for d in (4, 9, 14, 19, 24)]:
        raise ValueError("Expected the pinned 5-date Sentinel-2 sample")
    count = 0
    for row in raster["scenes"]:
        day = row["day"]
        product = row["product"]
        if not re.fullmatch(
            r"S2[BC]_MSIL2A_\d{8}T\d{6}_N\d{4}_R\d{3}_T11SLT_\d{8}T\d{6}\.SAFE", product
        ):
            raise ValueError("Unexpected product")
        chips = Path("data/chips")
        meta = chips / (day + ".json")
        source = json.loads((PLATFORM / meta).read_text())
        if source["report"] != row or len(source["records"]) != 182:
            raise ValueError("Raster report and chip metadata differ")
        copy_verified(PLATFORM / meta, BASE / meta)
        chip = chips / (day + ".npy")
        copy_verified(PLATFORM / chip, BASE / chip, row["sha256"])
        for entry in source["records"]:
            y, x = entry["chip_row"], entry["chip_col"]
            if type(x) is not int or type(y) is not int or entry["product_uri"] != product:
                raise ValueError("Invalid chip")
            path = Path("data/rgb") / product / name_at(y, x)
            copy_verified(PLATFORM / path, BASE / path)
            count += 1
    copy_verified(art / "raster.json", target / "raster.json")
    if len(records()) != count or count != 910:
        raise ValueError("Incomplete sample")
    verify()
    save(
        target / "core.json",
        dict(
            upstream=REV,
            rows=count,
            raster_sha256=digest(target / "raster.json"),
            previews_sha256=digest(target / "preview-sha256.json"),
        ),
    )
    print("Staged verified chips, metadata and RGBs", count)


if __name__ == "__main__":
    stage()
