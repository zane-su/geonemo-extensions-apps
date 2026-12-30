"""Prompted SAM 2.1 masks on the existing island candidate. No artificial ground truth."""

import os
import sys
from time import monotonic

from . import BASE, RESULTS, WEIGHTS, check, save, sha

sys.path.insert(0, str(BASE / "runtime"))
os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1", TOKENIZERS_PARALLELISM="false")
import numpy as np
import torch
from transformers import Sam2Model, Sam2Processor

from .bench import verify
from .island import island_chips


def infer(model, processor, image, boxes):
    width, height = image.size
    check(
        boxes and all(0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height for x1, y1, x2, y2 in boxes),
        "Invalid prompt",
    )
    inputs = processor(images=image, input_boxes=[boxes], return_tensors="pt")
    with torch.inference_mode():
        pred = model(**inputs, multimask_output=False)
    result = processor.post_process_masks(pred.pred_masks.cpu(), inputs["original_sizes"])[0]
    masks = result.numpy().reshape(len(boxes), height, width)
    check(masks.dtype == np.bool_ and torch.isfinite(pred.iou_scores).all(), "Invalid mask result")
    return masks


def load():
    torch.set_num_threads(8)
    torch.set_num_interop_threads(1)
    path = WEIGHTS / "sam"
    meta = verify(path)
    model, info = Sam2Model.from_pretrained(
        path, use_safetensors=True, local_files_only=True, output_loading_info=True
    )
    check(
        not any(
            info.get(k)
            for k in ("missing_keys", "mismatched_keys", "unexpected_keys", "error_msgs")
        ),
        str(info)[:200],
    )
    model.eval().requires_grad_(False)
    processor = Sam2Processor.from_pretrained(path, local_files_only=True)
    return model, processor, meta


def run():
    start = monotonic()
    path = WEIGHTS / "sam"
    model, processor, meta = load()
    rows = []
    arrays = {}
    for day, product, image, box, rule, valid in island_chips():
        x, y, x2, y2 = box
        boxes = [box, [x - 2, y - 2, x2 + 2, y2 + 2], [x + 2, y + 2, x2 - 2, y2 - 2]]
        masks = infer(model, processor, image, boxes) & valid
        mask = masks[0]
        counts = [int(m.sum()) for m in masks]
        denom = int((mask | rule).sum())
        rows.append(
            {
                "day": day,
                "product": product,
                "boxes_xyxy": boxes,
                "mask_pixels": counts,
                "rule_pixels": int(rule.sum()),
                "valid_pixels": int(valid.sum()),
                "agreement_iou": int((mask & rule).sum()) / denom if denom else None,
            }
        )
        arrays[day] = np.stack([rule, *masks])
    RESULTS.mkdir(exist_ok=True, parents=True)
    out = RESULTS / "sam.npz"
    np.savez_compressed(out, **arrays)
    summary = {
        "pack": "sam",
        "revision": meta["revision"],
        "device": "cpu",
        "samples": len(rows),
        "mask_pixels": [r["mask_pixels"][0] for r in rows],
        "rule_pixels": [r["rule_pixels"] for r in rows],
        "max_prompt_delta": max(
            abs(p - r["mask_pixels"][0]) for r in rows for p in r["mask_pixels"]
        ),
        "elapsed_s": round(monotonic() - start, 3),
    }
    save(
        RESULTS / "sam.json",
        {
            "model": meta["repo"],
            "weights": sha(path / "model.safetensors"),
            "summary": summary,
            "chip": "r6528 c9344",
            "source": "5-date stable rule candidate",
            "ground_truth": None,
            "sha256": sha(out),
            "mask_order": ["multispectral_rule", "sam", "expand_two_pixels", "contract_two_pixels"],
            "rows": rows,
        },
    )
    return summary
