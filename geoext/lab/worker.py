"""CPU workers for GeoNeMo's experimental Pack commands. Local files in, local files out."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import RESULTS, check, save, sha


def custom(model, paths, box):
    import numpy as np
    import torch
    from PIL import Image

    check(0 < len(paths) <= 32 and model in ("sam", "dinov3"), "Invalid image count or model")
    images = []
    for p in paths:
        with Image.open(p) as im:
            check(
                im.mode == "RGB" and im.width * im.height <= 4096**2,
                "Expected an RGB chip up to 16 megapixels",
            )
            images.append(im.copy())
    record = {"pack": model, "inputs": [sha(p) for p in paths], "box": box}
    if model == "sam":
        from .segment import infer, load

        check(
            len(images) == 1 and box is not None and len(box) == 4, "Expected one image and a box"
        )
        net, proc, source = load()
        values = infer(net, proc, images[0], [box])
        record.update(semantics="boolean_mask", revision=source["revision"])
    else:
        from .retrieval import load

        net, transform, dim, metadata = load(model)
        with torch.inference_mode():
            vectors = [net(transform(im).unsqueeze(0)) for im in images]
        values = torch.nn.functional.normalize(torch.cat(vectors).float(), dim=1).numpy()
        check(
            values.shape == (len(paths), dim)
            and np.isfinite(values).all()
            and np.allclose(np.linalg.norm(values, axis=1), 1, atol=2e-6),
            "Invalid embeddings",
        )
        record.update(semantics="unit_vectors", revision=metadata["revision"])
    job = hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest()
    out = RESULTS / "custom" / job
    out.mkdir(parents=True, exist_ok=True)
    result = out / (model + ".npy")
    with NamedTemporaryFile(dir=out, delete=False) as f:
        np.save(f, values, allow_pickle=False)
    Path(f.name).replace(result)
    record.update(shape=values.shape, output=str(result), sha256=sha(result))
    save(out / (model + ".json"), record)
    return record


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "kind",
        choices=["sam", "sam3", "dinov3", "olmoearth", "tessera", "remoteclip", "benchmark"],
    )
    parser.add_argument("--image", type=Path, action="append")
    parser.add_argument("--box")
    parser.add_argument("--sample", type=Path)
    parser.add_argument("--chip", type=str)
    parser.add_argument("--version", choices=("1.2", "1.3"))
    parser.add_argument("--joint", action="store_true")
    parser.add_argument("--text", type=str)
    args = parser.parse_args()
    if args.text is not None and args.kind != "sam3":
        parser.error("Text prompts require SAM 3")
    if (args.version or args.joint) and not (args.chip and args.kind == "olmoearth"):
        parser.error("Version and joint require an OlmoEarth chip")
    if args.kind == "sam3":
        from .sam3 import run

        if args.chip or args.sample or (args.image and len(args.image) != 1):
            parser.error("SAM 3 accepts one optional RGB image")
        result = run(args.image[0] if args.image else None, args.box, args.text)
    elif args.chip is not None:
        if args.sample or args.image or args.box or args.kind not in ("olmoearth", "tessera"):
            parser.error("Use --chip with olmoearth or tessera only")
        from .encoders import run_chip

        result = run_chip(args.kind, args.chip, args.version, args.joint)
    elif args.image:
        box = list(map(int, args.box.split(","))) if args.box else None
        result = custom(args.kind, args.image, box)
    elif args.kind in ("olmoearth", "tessera"):
        from .annual import run

        result = run(args.kind, args.sample)
    elif args.kind == "sam":
        from .segment import run

        result = run()
    elif args.kind == "benchmark":
        from .bench import audit

        result = audit()
    else:
        from .retrieval import run

        result = run(args.kind)
    print(json.dumps(result, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
