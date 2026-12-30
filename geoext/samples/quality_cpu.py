"""Quality at ingestion time only. OCM is run on raw R/G/NIR, never a display image."""

import os
import sys
from functools import lru_cache

import numpy as np

from geoext.lab import BASE, WEIGHTS, bench, check
from geoext.lab.prepare import OCM, REVISIONS

from .quality import RELEASE


@lru_cache(maxsize=1)
def detector():
    sys.path.insert(0, str(BASE / "quality/packages"))
    os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
    from importlib.metadata import version

    import torch
    from omnicloudmask import predict_from_array
    from omnicloudmask.download_models import get_models

    torch.set_num_threads(8)
    root = WEIGHTS / "ocm"
    sources = bench.verify(root)
    check(
        version("omnicloudmask") == "1.8.1"
        and sources["revision"] == REVISIONS[OCM]
        and sources["repo"] == OCM,
        "OCM version",
    )
    paths = {BASE / x["path"] for x in sources["files"]}
    check(
        len(paths) == 2
        and paths == {r["Path"] for r in get_models(model_version=4, model_dir=root)},
        "Wrong OCM weights",
    )
    return predict_from_array, {
        "method": RELEASE,
        "package": "omnicloudmask 1.8.1",
        "model_version": 4,
        "revision": sources["revision"],
        "bands": ["B4", "B3", "B8"],
        "weights": [x["sha256"] for x in sources["files"]],
        "patch_size": 512,
        "patch_overlap": 64,
        "classes": {
            "0": "clear",
            "1": "thick",
            "2": "thin",
            "3": "shadow",
            "255": "invalid",
        },
    }


def pct(mask):
    return round(float(np.mean(mask)) * 100, 6)


def diagnostics(rgb):
    # Descriptive exposure and Laplacian variance, not a cross-sensor calibration.
    gray = rgb.astype("float32").mean(axis=2)
    clipped = (rgb == 0).all(axis=2) | (rgb == 255).all(axis=2)
    lap = 4 * gray[1:-1, 1:-1] - gray[:-2, 1:-1] - gray[2:, 1:-1] - gray[1:-1, :-2] - gray[1:-1, 2:]
    return {
        "clipped_pct": pct(clipped),
        "unclipped_pct": pct(~clipped),
        "brightness": round(float(gray.mean()), 2),
        "sharpness": round(float(lap.var()), 3) if lap.size else None,
    }


def metrics(mask):
    valid = mask != 255
    check(
        mask.ndim == 2 and np.isin(mask, [0, 1, 2, 3, 255]).all(),
        "Unknown cloud classes",
    )

    def relative(yes):
        return pct(yes[valid]) if valid.any() else None

    return {
        "valid_pct": pct(valid),
        "clear_pct": pct(mask == 0),
        "cloud_pct": relative((mask == 1) | (mask == 2)),
        "shadow_pct": relative(mask == 3),
        "thick_pct": relative(mask == 1),
        "thin_pct": relative(mask == 2),
    }


def measure(arrays, optical_bands=None):
    q = diagnostics(arrays["rgb"])
    if "s1" in arrays:
        q["radar_valid_pct"] = pct(np.isfinite(arrays["s1"][0]))
    if "s2" in arrays and (optical_bands is not None or "s1" in arrays):
        pred, _ = detector()
        rgni = arrays["s2"][list(optical_bands or (3, 2, 7))]
        valid = (rgni > 0).all(axis=0)
        mask = np.full(valid.shape, 255, dtype="uint8")
        if valid.any():
            raw = pred(
                rgni,
                patch_size=min(512, *valid.shape),
                patch_overlap=64,
                model_version=4,
                destination_model_dir=WEIGHTS / "ocm",
                inference_device="cpu",
                mosaic_device="cpu",
            )[0]
            mask[valid] = raw[valid]
        arrays["cloud_mask"] = mask
        q.update(metrics(mask))
    return q


def overlay(rgb, mask):
    out = rgb.copy()
    for cls, color in [
        (1, [245, 141, 38]),
        (2, [222, 192, 255]),
        (3, [234, 71, 136]),
        (255, [70, 76, 85]),
    ]:
        idx = mask == cls
        out[idx] = np.asarray(color) * 0.78 + out[idx] * 0.22
    return out
