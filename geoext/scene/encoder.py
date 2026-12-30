"""Isolated, offline OpenCLIP worker. Model input is always text or pinned local imagery."""

import json
import os
import re
import sys
from time import monotonic

from .. import previews
from ..settings import BASE, save
from . import ARCH, ART, CACHE, CHECKSUM, CONTRACT, DIM, WEIGHTS, name_at, records, sha

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
sys.path.insert(0, str(CACHE / "runtime"))

import numpy as np
import open_clip
import torch
from PIL import Image


def load(threads=8, text_only=False):
    if torch.version.hip or torch.version.cuda or open_clip.__version__ != "3.2.0":
        raise RuntimeError("Use the pinned CPU runtime")
    if WEIGHTS.is_symlink() or sha(WEIGHTS) != CHECKSUM:
        raise ValueError("RemoteCLIP checkpoint integrity error")
    torch.set_num_threads(threads)
    torch.set_num_interop_threads(1)
    torch.set_float32_matmul_precision("highest")
    model, _, transform = open_clip.create_model_and_transforms(ARCH, pretrained=None, device="cpu")
    model.load_state_dict(torch.load(WEIGHTS, map_location="cpu", weights_only=True), strict=True)
    model.eval()
    model.requires_grad_(False)
    if text_only:
        del model.visual
    return model, open_clip.get_tokenizer(ARCH), transform


def checked(x):
    v = np.asarray(x)
    if (
        v.dtype != np.float32
        or v.ndim != 2
        or v.shape[1] != DIM
        or not np.isfinite(v).all()
        or np.max(np.abs(np.linalg.norm(v.astype(np.float64), axis=1) - 1)) > 2e-6
    ):
        raise ValueError("Invalid normalized features")
    return v


@torch.inference_mode()
def embed_images():
    ART.mkdir(parents=True, exist_ok=True)
    start = monotonic()
    ART.mkdir(parents=True, exist_ok=True)
    previews.verify()
    index = previews.inventory()
    model, _, preprocess = load(12)
    data = records()
    parts = []
    for offset in range(0, len(data), 32):
        batch = []
        for row in data[offset : offset + 32]:
            key = row["sensing_time"][:10], name_at(row["chip_row"], row["chip_col"])
            with Image.open(index[key]) as tile:
                batch.append(preprocess(tile))
        features = model.encode_image(torch.stack(batch), normalize=True)
        parts.append(checked(features.numpy()))
        if offset % 160 == 0:
            print(offset + len(batch), "images", round(monotonic() - start, 2), "s", flush=True)
    output = CACHE / (ARCH + ".npy")
    with output.with_suffix(".part").open("wb") as f:
        np.save(f, np.vstack(parts), allow_pickle=False)
    output.with_suffix(".part").replace(output)
    report = dict(
        encoder=CONTRACT,
        rows=[r["chip_id"] for r in data],
        sha256=sha(output),
        preview_manifest=sha(BASE / "artifacts/preview-sha256.json"),
        torch=torch.__version__,
        preprocess=re.sub(" at 0x[0-9a-f]+", "", str(preprocess)),
        seconds=round(monotonic() - start, 2),
    )
    save(ART / (ARCH + ".json"), report)
    print("CPU image embeddings", len(data), "x", DIM, report["seconds"], "s", flush=True)


@torch.inference_mode()
def encode(model, tokenizer, phrases):
    if (
        not isinstance(phrases, list)
        or not 1 <= len(phrases) <= 64
        or any(not isinstance(x, str) or not 1 <= len(x) <= 240 for x in phrases)
    ):
        raise ValueError("Invalid text batch")
    tensors = tokenizer(phrases)
    return checked(model.encode_text(tensors, normalize=True).numpy())


def serve():
    model, tokenizer, _ = load(text_only=True)
    for line in sys.stdin:
        try:
            values = encode(model, tokenizer, json.loads(line))
            response = values.tolist()
        except (ValueError, TypeError, RuntimeError):
            response = None
        print(json.dumps(response, separators=(",", ":"), allow_nan=False), flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:] == ["images"]:
        embed_images()
    elif sys.argv[1:] == ["text"]:
        serve()
    else:
        raise SystemExit("Choose images or text")
