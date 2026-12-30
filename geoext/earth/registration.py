"""Load extension hooks using GeoNeMo's PartRegistry. Keep the host API unchanged."""

from __future__ import annotations

from geoext.lab import BASE, RESULTS, WEIGHTS, save
from geoext.settings import AGENT, PLATFORM, ROOT

from . import NAMES, ONLINE, RUNS, SKILLS

PARTS = tuple("geoext.lab." + name + "_part" for name in NAMES)


def common():
    from .api import shared_router

    return shared_router()


def prepare():
    for folder in [RUNS, BASE / "datasets/sentinel2"]:
        if folder.resolve() != folder:
            raise ValueError("Unexpected run or dataset path")
        folder.mkdir(exist_ok=True, parents=True, mode=0o700)
    for name in (*NAMES, "samples", "quality"):
        if not (SKILLS / ("geonemo-" + name) / "SKILL.md").is_file():
            raise ValueError("Missing extension skill")
    save(
        BASE / "mcp.json",
        {
            "mcpServers": {
                "geonemo-earth": {
                    "command": str(AGENT),
                    "args": ["-B", "-m", "geoext.earth.mcp"],
                    "cwd": str(ROOT),
                    "env": {
                        "PYTHONPATH": str(ROOT),
                        "OPENBLAS_NUM_THREADS": "1",
                        "PYTHON_DOTENV_DISABLED": "1",
                    },
                }
            }
        },
    )
    save(ONLINE, {"modules": PARTS})


def readiness():
    """Cheap checks only. The worker verifies the model and dataset hashes."""
    full = PLATFORM / "maritime/products"
    multispectral = len(list(full.glob("S2*.SAFE/GRANULE/*/IMG_DATA/R20m/*_SCL_20m.jp2"))) == 5
    preview = (BASE.parent / "artifacts/preview-sha256.json").is_file()
    return {
        "sam": preview
        and (WEIGHTS / "sam/sources.json").is_file()
        and (BASE / "runtime/transformers").is_dir(),
        "sam3": preview
        and (WEIGHTS / "sam3/model.safetensors").is_file()
        and (BASE / "sam3-runtime/transformers").is_dir(),
        "dinov3": preview
        and (WEIGHTS / "dinov3/sources.json").is_file()
        and (RESULTS / "dinov3-sat493m-longbeach.npy").is_file(),
        "olmoearth": preview
        and multispectral
        and (WEIGHTS / "olmo-v13-base/weights.pth").is_file()
        and (BASE / "olmo-runtime/torch").is_dir(),
        "tessera": preview
        and multispectral
        and (WEIGHTS / "tessera-nano/sources.json").is_file()
        and (BASE / "olmo-runtime/torch").is_dir(),
    }
