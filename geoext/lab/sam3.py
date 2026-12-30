"""SAM 3 image inference on CPU, using independent interactive and concept prompts."""

import gc
import hashlib
import json
import os
import sys
from time import monotonic

from . import BASE, RESULTS, WEIGHTS, check, save, sha
from .prepare import SAM3_ORIGINAL, SAM3_SHA

sys.path.insert(0, str(BASE / "sam3-runtime"))
os.environ.update(
    HF_HUB_OFFLINE="1",
    HF_HUB_DISABLE_TELEMETRY="1",
    TOKENIZERS_PARALLELISM="false",
    HF_HUB_DISABLE_PROGRESS_BARS="1",
)
import numpy as np
import torch
import transformers
from PIL import Image
from transformers import (
    Sam3Model,
    Sam3Processor,
    Sam3TrackerModel,
    Sam3TrackerProcessor,
)

from .bench import verify
from .island import island_chips

PATH = WEIGHTS / "sam3"
THRESHOLD = 0.30


def preflight():
    from geoext.assets import check_sam3

    check_sam3(PATH)
    source = verify(PATH)
    entries = {x["path"]: x["sha256"] for x in source["files"]}
    check(
        entries.get("weights/sam3/model.safetensors") == SAM3_SHA,
        "SAM 3 checkpoint mismatch",
    )
    return {
        "pack": "sam3",
        "model": "facebook/sam3",
        "revision": SAM3_ORIGINAL,
        "distribution": source["repo"],
        "distribution_version": source["revision"],
        "weight_sha256": SAM3_SHA,
        "device": "cpu",
        "transformers": transformers.__version__,
        "torch": torch.__version__,
        "concept_threshold": THRESHOLD,
        "mask_threshold": 0.5,
    }


def load(mode):
    net, proc = (
        (Sam3TrackerModel, Sam3TrackerProcessor) if mode == "box" else (Sam3Model, Sam3Processor)
    )
    model, info = net.from_pretrained(
        PATH, local_files_only=True, use_safetensors=True, output_loading_info=True
    )
    issues = {k: len(v) for k, v in info.items() if v}
    check(not issues, f"SAM 3 {mode} weights mismatch: {issues} {str(info)[:350]}")
    model.eval().requires_grad_(False)
    return model, proc.from_pretrained(PATH, local_files_only=True)


def boxes_ok(boxes, image):
    return all(
        len(b) == 4 and 0 <= b[0] < b[2] <= image.width and 0 <= b[1] < b[3] <= image.height
        for b in boxes
    )


@torch.inference_mode()
def boxed(model, processor, image, boxes):
    check(bool(boxes) and boxes_ok(boxes, image), "Invalid SAM 3 box")
    batch = processor(images=image, input_boxes=[boxes], return_tensors="pt")
    out = model(**batch, multimask_output=False)
    check(
        torch.isfinite(out.pred_masks).all() and torch.isfinite(out.iou_scores).all(),
        "Nonfinite tracker output",
    )
    masks = processor.post_process_masks(out.pred_masks, batch["original_sizes"])[0]
    masks = masks.numpy().reshape(len(boxes), image.height, image.width)
    check(masks.dtype == np.bool_, "Expected boolean masks")
    return masks, out.iou_scores.flatten().tolist()


@torch.inference_mode()
def concept(model, processor, image, text):
    # No location, box or spectral prior is passed to the concept detector.
    batch = processor(images=image, text=text, return_tensors="pt")
    out = model(**batch)
    check(
        all(torch.isfinite(x).all() for x in [out.pred_logits, out.pred_masks, out.pred_boxes]),
        "Nonfinite detector output",
    )
    row = processor.post_process_instance_segmentation(
        out, threshold=THRESHOLD, mask_threshold=0.5, target_sizes=[(image.height, image.width)]
    )[0]
    scores = row["scores"]
    check(torch.isfinite(scores).all(), "Invalid detection scores")
    masks = (
        row["masks"].bool().numpy()
        if len(scores)
        else np.zeros((0, image.height, image.width), dtype=bool)
    )
    return masks, scores.tolist(), row["boxes"].tolist()


def overlap(a, b):
    n = int((a | b).sum())
    return float((a & b).sum() / n) if n else None


def example(meta, start):
    scenes = list(island_chips())
    rows = []
    arrays = {}
    model, proc = load("box")
    for day, product, im, box, rule, valid in scenes:
        a, b, c, d = box
        prompts = [box, [a - 2, b - 2, c + 2, d + 2], [a + 2, b + 2, c - 2, d - 2]]
        masks, scores = boxed(model, proc, im, prompts)
        masks &= valid
        arrays[day] = np.stack([rule, *masks])
        rows.append(
            {
                "day": day,
                "product": product,
                "boxes_xyxy": prompts,
                "mask_pixels": masks.sum(axis=(1, 2)).tolist(),
                "predicted_iou": scores,
                "rule_pixels": int(rule.sum()),
                "agreement_iou": overlap(masks[0], rule),
            }
        )
        print(day, "box", rows[-1]["mask_pixels"], file=sys.stderr, flush=True)
    del model, proc
    gc.collect()
    model, proc = load("text")
    for row, (day, _, im, _, rule, valid) in zip(rows, scenes, strict=True):
        masks, scores, boxes = concept(model, proc, im, "island")
        masks &= valid
        union = masks.any(axis=0)
        arrays[day + "_instances"] = masks
        arrays[day] = np.concatenate((arrays[day], union[None]), axis=0)
        row.update(
            text_instances=len(scores),
            text_scores=scores,
            text_boxes=boxes,
            text_pixels=int(union.sum()),
            text_rule_iou=overlap(union, rule),
        )
        print(day, "island", len(scores), row["text_pixels"], file=sys.stderr, flush=True)
    dest = RESULTS / "sam3.npz"
    np.savez_compressed(dest, **arrays)
    summary = {
        "pack": "sam3",
        "chip": "r6528 c9344",
        "days": len(rows),
        "mask_pixels": [r["mask_pixels"][0] for r in rows],
        "max_prompt_delta": max(
            abs(n - r["mask_pixels"][0]) for r in rows for n in r["mask_pixels"]
        ),
        "mean_rule_iou": float(np.mean([r["agreement_iou"] for r in rows])),
        "text_instances": [r["text_instances"] for r in rows],
        "text_pixels": [r["text_pixels"] for r in rows],
        "elapsed_s": round(monotonic() - start, 3),
    }
    save(
        dest.with_suffix(".json"),
        {
            **meta,
            "summary": summary,
            "text": "island",
            "rows": rows,
            "ground_truth": None,
            "mask_order": [
                "multispectral_rule",
                "box",
                "expand_two_pixels",
                "contract_two_pixels",
                "text_union",
            ],
            "sha256": sha(dest),
        },
    )
    return summary


def run(path=None, box=None, text=None):
    start = monotonic()
    torch.set_num_threads(8)
    torch.set_num_interop_threads(1)
    if path is None:
        check(box is None and text is None, "A custom prompt needs an image")
        RESULTS.mkdir(parents=True, exist_ok=True)
        return example(preflight(), start)
    check((box is None) != (text is None), "Choose box or text")
    with Image.open(path) as src:
        check(src.mode == "RGB" and src.width * src.height <= 2048**2, "Expected a small RGB image")
        im = src.copy()
    if text is not None:
        text = text.strip()
        check(0 < len(text) <= 160, "Provide a short description")
        mode = "text"
    else:
        box = [int(s) for s in box.split(",")]
        check(boxes_ok([box], im), "Invalid prompt box")
        mode = "box"
    meta = {**preflight(), "input": sha(path), "text": text, "box": box, "mode": mode}
    job = hashlib.sha256(json.dumps(meta, sort_keys=True).encode()).hexdigest()
    model, proc = load(mode)
    if mode == "box":
        masks, scores = boxed(model, proc, im, [box])
        meta["predicted_iou"] = scores
    else:
        masks, scores, boxes = concept(model, proc, im, text)
        meta.update(scores=scores, boxes_xyxy=boxes)
    folder = RESULTS / "custom" / job
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / "sam3.npy"
    np.save(file, masks, allow_pickle=False)
    meta.update(
        shape=masks.shape,
        output=str(file),
        sha256=sha(file),
        pixels=masks.sum(axis=(1, 2)).tolist(),
    )
    save(file.with_suffix(".json"), meta)
    return meta
