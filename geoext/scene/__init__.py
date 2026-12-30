"""Local cross-modal retrieval over the published Sentinel-2 RGB cutouts."""

import json
from hashlib import file_digest

from ..settings import BASE, DATA

ART = BASE / "artifacts/scene-search"
CACHE = BASE / "scene"
from ..settings import CPU as CPU

CORPUS = "remoteclip-local-rgb"
DIM = 512
ARCH = "ViT-B-32"
WEIGHTS = BASE / "models/scene" / f"RemoteCLIP-{ARCH}.pt"
CHECKSUM = "60014e395d930a3f2963d1d89c8522bf4ad56775571e4356e866864789af85c4"
REVISION = "bf1d8a3ccf2ddbf7c875705e46373bfe542bce38"
CONTRACT = dict(
    version=1,
    model_repo="chendelong/RemoteCLIP",
    model_file=WEIGHTS.name,
    model_revision=REVISION,
    weights_sha256=CHECKSUM,
    sensor="sentinel-2-l2a",
    precision="fp32",
    encoder_impl="open_clip_torch-3.2.0",
    preprocessing="s2-amd-rgb-webp-2500-gamma0.6-clip-bicubic-224-v1",
    chip_size=128,
    vector_dim=DIM,
    vector_normalization="l2",
)


def sha(path):
    with path.open("rb") as fh:
        return file_digest(fh, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def name_at(row, col):
    return f"r{row}_c{col}_s128.webp"


def records():
    """Preserve the registered row order across both embedding spaces."""
    result = []
    for scene in read(BASE / "artifacts/raster.json")["scenes"]:
        day = scene["day"]
        meta = read(DATA / "chips" / (day + ".json"))
        if meta["report"] != scene or scene["count"] != len(meta["records"]):
            raise ValueError("Mismatched release metadata")
        for row in meta["records"]:
            if row["product_uri"] != scene["product"] or row["sensing_time"][:10] != day:
                raise ValueError("Mismatched product or date")
            result.append(row)
    if len(result) != 910 or len({r["chip_id"] for r in result}) != len(result):
        raise ValueError("Missing or repeated chips")
    return result
