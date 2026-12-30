"""CPU retrieval pilots on identical RGB inputs. Never load model code from a checkpoint."""

import os
import time

from . import RESULTS, WEIGHTS, check, save, sha

os.environ.update(HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
import numpy as np
import torch

from .bench import eurosat, levir, verify


def score(features, names, gallery, query):
    check(set(gallery).isdisjoint(query) and len(gallery) >= 5 and len(query) > 0, "Split overlap")
    labels = np.array([r["label"] for r in names])
    distances = features[query] @ features[gallery].T
    indices = np.asarray(gallery)[np.argsort(-distances, axis=1, kind="stable")[:, :5]]
    hits = labels[indices] == labels[query, None]
    records = [
        {"query": names[src]["name"], "hits": [names[idx]["name"] for idx in top]}
        for src, top in zip(query, indices, strict=True)
    ]
    return {
        "count": len(query),
        "top1_correct": int(hits[:, 0].sum()),
        "top1": float(hits[:, 0].mean()),
        "any_at_5": float(hits.any(axis=1).mean()),
        "precision_at_5": float(hits.mean()),
        "neighbors": records,
    }


def scene_pairs(features, labels):
    """Keep one chip per held-out pair. Fit on all other complete source scenes."""
    scenes = sorted({r["scene"] for r in labels})
    check(len(scenes) >= 2 and len(features) == len(labels), "Need at least two paired scenes")
    for scene in scenes:
        pair = [r["positive"] for r in labels if r["scene"] == scene]
        check(len(pair) == 2 and sum(pair) == 1, "Scene split")
    results = []
    for scene in scenes:
        refs = [i for i, r in enumerate(labels) if r["scene"] != scene]
        hold = [i for i, r in enumerate(labels) if r["scene"] == scene]
        centers = []
        for positive in [True, False]:
            pool = features[[i for i in refs if labels[i]["positive"] == positive]]
            center = pool.mean(axis=0)
            check(np.linalg.norm(center) > 0, "Zero centroid")
            centers.append(center / np.linalg.norm(center))
        score = features[hold] @ (centers[0] - centers[1])
        # Ties are reported separately, never broken using the ground truth.
        tie = bool(np.isclose(score[0], score[1], rtol=0, atol=1e-8))
        pick = None if tie else labels[hold[int(np.argmax(score))]]
        results.append(
            {
                "scene": scene,
                "tie": tie,
                "selected": pick["name"] if pick else None,
                "positive_selected": bool(pick and pick["positive"]),
                "boxes_retained": len(pick["boxes_xyxy"]) if pick else 0,
                "chips": [
                    {
                        "name": labels[idx]["name"],
                        "score": float(s),
                        "boxes": len(labels[idx]["boxes_xyxy"]),
                    }
                    for s, idx in zip(score, hold, strict=True)
                ],
            }
        )
    return {
        "held_out_scenes": len(results),
        "ties": sum(r["tie"] for r in results),
        "positive_chips_selected": sum(r["positive_selected"] for r in results),
        "boxes_in_selected_chips": sum(r["boxes_retained"] for r in results),
        "boxes_total": sum(len(r["boxes_xyxy"]) for r in labels),
        "results": results,
    }


def load(name):
    if name == "remoteclip":
        from geoext.scene import CONTRACT, encoder

        model, _, transform = encoder.load(threads=8)
        return (
            model.encode_image,
            transform,
            512,
            {
                "model": CONTRACT["model_repo"],
                "revision": CONTRACT["model_revision"],
                "weights": CONTRACT["weights_sha256"],
                "preprocess": "remoteclip-rgb-224",
            },
        )
    check(name == "dinov3", "Unknown model")
    import timm
    from safetensors.torch import load_file

    torch.set_num_threads(8)
    torch.set_num_interop_threads(1)
    root = WEIGHTS / "dinov3"
    source = verify(root)
    model = timm.create_model("vit_large_patch16_dinov3.sat493m", pretrained=False)
    weights = load_file(root / "model.safetensors", device="cpu")
    model.load_state_dict(weights, strict=True)
    model.eval().requires_grad_(False)
    cfg = timm.data.resolve_model_data_config(model)
    transform = timm.data.create_transform(**cfg, is_training=False)
    return (
        model,
        transform,
        1024,
        {
            "model": source["repo"],
            "revision": source["revision"],
            "timm": timm.__version__,
            "weights": sha(root / "model.safetensors"),
            "preprocess": cfg,
        },
    )


@torch.inference_mode()
def run(name):
    start = time.monotonic()
    samples = [r for r in eurosat() if r[0]["split"] != "test"]
    detection = levir()
    names = [r for r, _ in samples]
    encode, transform, dimension, provenance = load(name)
    init = time.monotonic()
    imgs = [im for _, im in samples + detection]
    features = []
    for i in range(0, len(imgs), 4):
        inputs = torch.stack([transform(im) for im in imgs[i : i + 4]])
        values = encode(inputs).float()
        features.append(torch.nn.functional.normalize(values, dim=1).cpu().numpy())
    vec = np.concatenate(features)
    check(
        vec.shape == (len(imgs), dimension)
        and np.isfinite(vec).all()
        and np.allclose(np.linalg.norm(vec, axis=1), 1, atol=2e-6),
        "Invalid embeddings",
    )
    gallery = [i for i, t in enumerate(names) if t["split"] == "train"]
    query = [i for i, t in enumerate(names) if t["split"] == "val"]
    retrieval = score(vec[: len(names)], names, gallery, query)
    coarse = scene_pairs(vec[len(names) :], [r for r, _ in detection])
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / (name + ".npy")
    np.save(out, vec, allow_pickle=False)
    totals = {
        "pack": name,
        "device": "cpu",
        "dimension": dimension,
        "encoded": len(vec),
        "gallery": len(gallery),
        "val_top1": retrieval["top1_correct"],
        "queries": len(query),
        "precision5": retrieval["precision_at_5"],
        "paired_chips_hit": coarse["positive_chips_selected"],
        "pairs": coarse["held_out_scenes"],
        "boxes_retained": coarse["boxes_in_selected_chips"],
        "boxes_total": coarse["boxes_total"],
        "setup_s": round(init - start, 3),
        "run_s": round(time.monotonic() - init, 3),
    }
    save(
        RESULTS / (name + ".json"),
        {
            "summary": totals,
            "provenance": provenance,
            "sha256": sha(out),
            "row_names": [r["name"] for r, _ in samples + detection],
            "eurosat": retrieval,
            "levir": coarse,
        },
    )
    return totals
