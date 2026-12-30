"""Local, bounded GeoNeMo worked examples on CPU, with a loopback-only vision provider."""

import json
from hashlib import file_digest, sha256
from pathlib import Path

from geoext.settings import BASE, DATA, EXAMPLES, REV, SRC

COLLECTION = EXAMPLES
MEDIA = DATA / "media" / COLLECTION
INPUTS = DATA / COLLECTION
ART = BASE / "artifacts" / COLLECTION
SKILLS = SRC / "skills/skills"
from geoext.settings import UV as UV

LOCK = Path(__file__).with_name("sources.lock.json")
REPORT = ART / "report.html"
DAY_A, DAY_B = "2026-10-04", "2026-10-14"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    if isinstance(data, bytes):
        return sha256(data).hexdigest()
    with data.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_bytes())


def verify_source_files():
    lock = read(LOCK)
    check(lock["revision"] == REV, "Source revision mismatch")
    for name, checksum in lock["files"].items():
        path = DATA / name
        check(
            path.resolve() == path and DATA in path.parents and digest(path) == checksum,
            f"来源文件与锁定摘要不同，停止执行 {path.name}",
        )
    return read(INPUTS / "records.json")
