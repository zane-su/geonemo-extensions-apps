"""Shared local model code for the independent CLI and isolated GeoNeMo CPU jobs."""

import json
from hashlib import file_digest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / "local/geo/lab"
DATA = BASE / "datasets"
WEIGHTS = BASE / "weights"
RESULTS = BASE / "results"
from geoext.settings import CPU as CPU
from geoext.settings import PY

SERVER = PY


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def save(path, obj):
    from geoext.settings import save as atomic_save

    path.parent.mkdir(exist_ok=True, parents=True)
    atomic_save(path, obj)


def sha(path):
    with path.open("rb") as fp:
        return file_digest(fp, "sha256").hexdigest()
