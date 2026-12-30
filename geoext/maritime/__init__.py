"""Read-only access to CPU Maritime receipts. New submissions use its stdio MCP."""

import json
import re

from geoext.settings import PLATFORM, REV, ROOT, SRC

BASE = PLATFORM / "maritime"
PACK = SRC / "packs/maritime"
COLLECTION = "maritime-amd"
__all__ = ["BASE", "COLLECTION", "PACK", "ROOT"]

REVISION = REV
# The AOI and chip grid are part of the platform's fixed Clay dataset contract.
BOX = (-118.29, 33.63, -118.10, 33.78)
SIZE = 128
RECORDS = ("s1-20261020",) + tuple("s2-202610" + d for d in ("04", "09", "14", "19", "24"))


def check(ok, message):
    if not ok:
        raise ValueError(message)


def current(record):
    check(record in RECORDS, "Unknown product")
    path = BASE / "evidence" / record / "current.json"
    check(path.resolve() == path, "Unexpected link")
    uid = json.loads(path.read_text())["run_id"]
    check(
        re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", uid), "Invalid detector run ID"
    )
    work = path.parent / uid
    check(
        work.resolve() == work and (work / "proof.json").is_file(),
        "Wait for a completed Maritime job",
    )
    return work
