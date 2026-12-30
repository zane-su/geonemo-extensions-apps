"""Local OlmoEarth and TESSERA inference. Outputs have distinct spaces from annual products."""

import importlib.util
import os
import re
import sys
from time import monotonic
from types import ModuleType

from . import BASE, RESULTS, WEIGHTS, check, save, sha
from .bench import verify
from .chip import inputs

# Import only in the dedicated process, before torch.
sys.path.insert(0, str(BASE / "olmo-runtime"))
os.environ.update(
    HF_HUB_OFFLINE="1", TORCH_FORCE_WEIGHTS_ONLY_LOAD="1", HF_HUB_DISABLE_TELEMETRY="1"
)
import numpy as np
import rasterio
import torch

OLMO = WEIGHTS / "olmo-nano"
OLMO13 = WEIGHTS / "olmo-v13-base"
TESS = WEIGHTS / "tessera-nano"


def olmo(y, x):
    from olmoearth_pretrain.data.constants import Modality
    from olmoearth_pretrain.data.normalize import Normalizer, Strategy
    from olmoearth_pretrain.datatypes import MaskedOlmoEarthSample, MaskValue
    from olmoearth_pretrain.model_loader import load_model_from_path

    receipt = verify(OLMO)
    check(
        sha(OLMO / "weights.pth")
        == "2773fca48c238d78adde5e83b7d140a63d36c9e5f73746b8dbadaed743020378"
        and sha(OLMO / "config.json")
        == "4cd2888e79dc543f262cc3d86fcd30d667068fd53a728ca5bd306d5ddb509d1d",
        "Unexpected OlmoEarth checkpoint",
    )
    model = load_model_from_path(OLMO, load_weights=False)
    model.load_state_dict(
        torch.load(OLMO / "weights.pth", map_location="cpu", weights_only=True), strict=True
    )
    model.eval()
    modality = Modality.SENTINEL2_L2A
    bands = modality.band_order
    doc, values, valid, days = inputs(y, x, bands)
    # If a patch contains any unsupported pixel, omit the entire patch.
    support = valid.reshape(5, 32, 4, 32, 4).all(axis=(2, 4))
    check(support.any(axis=(1, 2)).all(), "No clear 4x4 patch on at least one date")
    norm = Normalizer(Strategy.COMPUTED)
    output = []
    for i, day in enumerate(days):
        data = norm.normalize(modality, values[i][None, :, :, None, :])
        ok = support[i].repeat(4, axis=0).repeat(4, axis=1)
        mask = np.where(ok, MaskValue.ONLINE_ENCODER.value, MaskValue.MISSING.value)
        sample = MaskedOlmoEarthSample(
            sentinel2_l2a=torch.tensor(data, dtype=torch.float32),
            sentinel2_l2a_mask=torch.tensor(mask, dtype=torch.float32)[
                None, :, :, None, None
            ].repeat(1, 1, 1, 1, 3),
            timestamps=torch.tensor([[[day.day, day.month - 1, day.year]]]),
        )
        bundle = model.encoder(sample, fast_pass=True, patch_size=4)["tokens_and_masks"]
        output.append(bundle.sentinel2_l2a.mean(dim=[3, 4])[0].float().numpy())
    info = {
        "step_m": 40,
        "time": "per observation",
        "valid_patches": support.sum(axis=(1, 2)).tolist(),
    }
    return doc, bands, receipt, np.stack(output), support, info


def olmo13(y, x, *, joint=False):
    """Read the trained v1.3 student on a 10m query grid. The encoder consumes 4×4 patches."""
    from olmoearth_pretrain.data.constants import Modality
    from olmoearth_pretrain.data.normalize import Normalizer, Strategy
    from olmoearth_pretrain.datatypes import MaskedOlmoEarthSample, MaskValue
    from olmoearth_pretrain.model_loader import load_model_from_path

    receipt = verify(OLMO13)
    check(
        sha(OLMO13 / "weights.pth")
        == "569186e3eac5534c8bcd1b22c2cc63796b5ac65c36aff6d55563adfebf5b0092"
        and sha(OLMO13 / "config.json")
        == "69ecd26e1b2b9e0189904c29108b3bb31e4b9e869445b63693a361c8b7d9ca49",
        "Unexpected OlmoEarth v1.3 Base checkpoint",
    )
    model = load_model_from_path(OLMO13, load_weights=False)
    model.load_state_dict(
        torch.load(OLMO13 / "weights.pth", map_location="cpu", weights_only=True), strict=True
    )
    model.eval()
    modality = Modality.SENTINEL2_L2A
    bands = modality.band_order
    doc, values, valid, days = inputs(y, x, bands)
    support = valid.reshape(5, 32, 4, 32, 4).all(axis=(2, 4)).repeat(4, axis=1).repeat(4, axis=2)
    check(support.any(axis=(1, 2)).all(), "An observation has no clear 4x4 patch")
    norm = Normalizer(Strategy.COMPUTED)
    output = []
    for ix in [list(range(5))] if joint else [[j] for j in range(5)]:
        raw = values[ix].transpose(1, 2, 0, 3)[None]
        normalized = norm.normalize(modality, raw)
        ok = support[ix].transpose(1, 2, 0)[None, ..., None]
        mask = np.where(ok, MaskValue.ONLINE_ENCODER.value, MaskValue.MISSING.value)
        # v1.3 tokenizes all 12 optical bands as one group, versus three for v1.2.
        sample = MaskedOlmoEarthSample(
            sentinel2_l2a=torch.tensor(np.where(ok, normalized, 0), dtype=torch.float32),
            sentinel2_l2a_mask=torch.tensor(mask, dtype=torch.float32),
            timestamps=torch.tensor([[[days[j].day, days[j].month - 1, days[j].year] for j in ix]]),
        )
        result = model.encoder(sample, patch_size=4, location_query_patch_size=1, fast_pass=False)
        v = result["student_location_tokens"][0].float().numpy().copy()
        check(v.shape == (128, 128, 128), "Unexpected OlmoEarth v1.3 grid")
        output.append(v)
        del result
    info = {
        "step_m": 10,
        "encoder_patch": 4,
        "query_patch": 1,
        "field": "student_location_tokens",
        "time": "five October observations, S2 only" if joint else "per observation",
        "supported_pixels_per_day": support.sum(axis=(1, 2)).tolist(),
    }
    return (
        doc,
        bands,
        receipt,
        output[0] if joint else np.stack(output),
        support.any(axis=0) if joint else support,
        info,
    )


def tessera_modules():
    """Allow only the two inspected reference modules from the pinned Nano repository."""
    package = "tessera_pinned_nano"
    pkg = ModuleType(package)
    pkg.__path__ = []
    sys.modules[package] = pkg
    modules = []
    for name, digest in [
        ("model", "4dd42f8a885eff6787464f9f75298c2385a5c4720b61ece0d46a55c49f990a26"),
        ("infer", "2c03d3df45a64db7191122398d40a793eafb139977ae326f082ce6375a8a507e"),
    ]:
        file = TESS / (name + ".py")
        check(sha(file) == digest, "TESSERA reference implementation changed")
        spec = importlib.util.spec_from_file_location(package + "." + name, file)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = mod
        spec.loader.exec_module(mod)
        modules.append(mod)
    return modules


def tessera(y, x):
    receipt = verify(TESS)
    checkpoint = TESS / "ckpt/student_nano.pt"
    check(
        sha(checkpoint) == "bc9929e3643dfab2744c2ce14e7c14f698703a94e9562e4e0982f9d6540b0691",
        "Unexpected TESSERA checkpoint",
    )
    net, infer = tessera_modules()
    state = torch.load(checkpoint, map_location="cpu", weights_only=True)
    cfg = state["args"]
    options = {
        n: cfg[n]
        for n in (
            "repr_dim",
            "latent_dim",
            "num_layers",
            "nhead",
            "dim_feedforward",
            "max_seq_len",
            "enable_qk_norm",
        )
    }
    model = net.PixelStudent(
        **options, dropout=0.0, matryoshka_dims=tuple(map(int, cfg["matryoshka_dims"].split(",")))
    )
    model.load_state_dict(state["model"], strict=True)
    model.eval()
    bands = net.S2_BAND_ORDER
    doc, values, valid, days = inputs(y, x, bands)
    doys = np.array([d.timetuple().tm_yday for d in days], dtype=np.int32)
    features = infer.encode_tile(
        model,
        values.astype(np.float32),
        doys,
        s2_masks=valid,
        batch_pixels=512,
        device=torch.device("cpu"),
    )
    check(features.shape == (128, 128, 128), "TESSERA output geometry")
    info = {
        "step_m": 10,
        "time": "October 2026 only, S2 only",
        "doys": doys.tolist(),
        "clear_observation_histogram": np.bincount(valid.sum(axis=0).ravel(), minlength=6).tolist(),
    }
    return doc, bands, receipt, features, valid.any(axis=0), info


@torch.inference_mode()
def run_chip(model, chip, version=None, joint=False):
    start = monotonic()
    check(re.fullmatch(r"[0-9]{1,5},[0-9]{1,5}", chip), "Use a local chip's row,column")
    y, x = map(int, chip.split(","))
    check(torch.__version__ == "2.9.1+cpu", "Install the pinned encoder runtime first")
    check(
        model == "olmoearth" or (version is None and not joint),
        "Version and joint only apply to OlmoEarth",
    )
    check(
        version in (None, "1.2", "1.3") and not (joint and version == "1.2"),
        "Unsupported encoder mode",
    )
    use_base = model == "olmoearth" and version != "1.2"
    stem = ("olmoearth-v13-joint" if joint else "olmoearth-v13") if use_base else model
    torch.set_num_threads(8)
    torch.set_num_interop_threads(1)
    with rasterio.Env(GDAL_NUM_THREADS="2", OPJ_NUM_THREADS="2"):
        encoded = (
            olmo13(y, x, joint=joint)
            if use_base
            else {"olmoearth": olmo, "tessera": tessera}[model](y, x)
        )
        doc, bands, source, features, valid, info = encoded
    check(
        features.shape[:-1] == valid.shape
        and np.isfinite(features[valid]).all()
        and np.all(np.linalg.norm(features[valid], axis=-1) > 0),
        "Invalid encoder output",
    )
    features[~valid] = 0
    folder = RESULTS / "local-encoders" / f"r{y}_c{x}_s128"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / (stem + ".npz")
    np.savez_compressed(out, features=features, valid=valid)
    result = {
        "pack": model,
        "model": source["repo"],
        "revision": source["revision"],
        "torch": torch.__version__,
        "mode": "local S2 encoder",
        "chip": chip,
        "shape": list(features.shape),
        "valid": int(valid.sum()),
        "seconds": round(monotonic() - start, 3),
        "output": str(out),
        "sha256": sha(out),
        **info,
    }
    save(
        out.with_suffix(".json"),
        {
            "summary": result,
            "input": doc,
            "band_order": bands,
            "validity": "SCL classes 4,5,6 and nonzero DN in every required band. Use the output validity mask.",
        },
    )
    return result
