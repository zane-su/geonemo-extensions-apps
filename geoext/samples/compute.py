"""Version-pinned CPU tasks. Labels never enter an image encoder or prompt."""

import re

import numpy as np
from PIL import Image, ImageDraw

from geoext.earth import artifact, task
from geoext.lab import check
from geoext.lab.bench import water_metrics

from . import EMBED, asset, dataset
from .quality import QUALITY
from .quality_cpu import overlay


def sample(doc, uid):
    with np.load(asset(doc, uid + ".npz"), allow_pickle=False) as a:
        return dict(a)


def visual(folder, frame, kind, img):
    name = f"{kind}-{frame['index']}.png"
    img.save(folder / name)
    frame[kind] = name


def boxed(rgb, boxes):
    im = Image.fromarray(rgb)
    draw = ImageDraw.Draw(im)
    for b in boxes:
        draw.rectangle(tuple(b), outline="#ffce46", width=2)
    return im


def vector_job(folder, doc, spec, model, meta):
    op = spec["operation"]
    vectors = np.load(asset(doc, model + ".npy"), allow_pickle=False)
    check(
        vectors.shape == (len(meta), doc["encoders"][model]["dimension"])
        and np.isfinite(vectors).all(),
        "Invalid gallery",
    )
    frames = []
    selected = []
    if op == "sample_screen":
        from geoext.lab.retrieval import scene_pairs

        pairs = scene_pairs(vectors, list(meta.values()))
        pairs["results"].sort(key=lambda r: -abs(r["chips"][0]["score"] - r["chips"][1]["score"]))
        byname = {r["name"]: i for i, r in meta.items()}
        for j, r in enumerate(pairs.pop("results")):
            order = sorted(r["chips"], key=lambda c: -c["score"])
            ids = [byname[c["name"]] for c in order]
            winner = byname.get(r["selected"])
            if winner:
                selected.append(winner)
            f = {
                "id": ids[0],
                "other": ids[1],
                "index": j,
                "scene": r["scene"],
                "winner": winner,
                "correct": r["positive_selected"],
                "scores": [c["score"] for c in order],
                "boxes": [c["boxes"] for c in order],
            }
            for uid, kind in zip(ids, ["source", "layer"], strict=True):
                visual(folder, f, kind, boxed(sample(doc, uid)["rgb"], meta[uid]["boxes_xyxy"]))
            frames.append(f)
        np.savez_compressed(folder / "data.npz", scores=np.asarray([f["scores"] for f in frames]))
        stats = pairs
    else:
        pos = {v: i for i, v in enumerate(meta)}
        queries = spec["samples"]
        pool = [i for i, r in meta.items() if r["split"] == "train"] or [
            i for i, r in meta.items() if r["split"] != "test"
        ]

        def candidate(q, uid):
            return uid != q and (
                not doc.get("timeseries") or meta[uid]["scene"] != meta[q]["scene"]
            )

        k = min(spec["args"]["k"], min(sum(candidate(q, v) for v in pool) for q in queries))
        check(k > 0, "没有其他地点的样本")
        scores = vectors[[pos[i] for i in queries]] @ vectors[[pos[i] for i in pool]].T
        correct = []
        for j, q in enumerate(queries):
            hits = []
            for idx in np.argsort(-scores[j], kind="stable"):
                uid = pool[idx]
                if not candidate(q, uid):
                    continue
                hits.append(
                    {"id": uid, "label": meta[uid].get("label"), "score": float(scores[j, idx])}
                )
                if len(hits) == k:
                    break
            label = meta[q].get("label")
            if label and all(h["label"] for h in hits):
                correct.append([h["label"] == label for h in hits])
            f = {"id": q, "index": j, "label": label, "hits": hits}
            visual(folder, f, "source", Image.fromarray(sample(doc, q)["rgb"]))
            visual(folder, f, "layer", Image.fromarray(sample(doc, hits[0]["id"])["rgb"]))
            frames.append(f)
        stats = {"queries": len(queries), "gallery": len(pool), "k": k, "scored": len(correct)}
        if correct:
            stats.update(
                top1_correct=sum(c[0] for c in correct), precision_at_k=float(np.mean(correct))
            )
        if len(queries) == 1:
            selected = [h["id"] for h in frames[0]["hits"]]
        np.savez_compressed(
            folder / "data.npz",
            scores=scores,
            queries=np.asarray(queries),
            gallery=np.asarray(pool),
        )
    return {
        "revision": doc["encoders"][model]["revision"],
        "selection": selected,
        "frames": frames,
        "stats": stats,
        "embedding": doc["encoders"][model],
        "index_sha256": doc["files"][model + ".npy"],
    }


def predictor(spec, model):
    text = spec["args"].get("prompt", "")
    if model in ("ndwi", "vv"):

        def threshold(uid, a):
            mask = a["s1"][0] < -17 if model == "vv" else a["s2"][2] > a["s2"][7]
            return mask[None], {}

        return threshold, "threshold-v1"
    concept = bool(re.fullmatch("[A-Za-z][A-Za-z -]*", text))
    if model == "sam3":
        from geoext.lab import sam3

        sam3.torch.set_num_threads(8)
        sam3.torch.set_num_interop_threads(1)
        revision = sam3.preflight()["revision"]
        net, proc = sam3.load("text" if concept else "box")
    else:
        from geoext.lab import segment

        net, proc, details = segment.load()
        revision = details["revision"]

    def run(uid, a):
        im = Image.fromarray(a["rgb"])
        if concept:
            masks, scores, boxes = sam3.concept(net, proc, im, text)
            return masks, {"instances": len(masks), "scores": scores, "predicted_boxes": boxes}
        if text == "upstream_box":
            path = artifact(task(spec["parents"][0]), "data.npz")
            with np.load(path, allow_pickle=False) as src:
                y, x = np.nonzero(src[uid])
                b = [int(x.min()), int(y.min()), int(x.max() + 1), int(y.max() + 1)]
        else:
            b = list(map(int, text.split(",")))
        masks = (
            sam3.boxed(net, proc, im, [b])[0]
            if model == "sam3"
            else segment.infer(net, proc, im, [b])
        )
        return masks, {"box": b}

    return run, revision


def quality_job(folder, doc, spec, model, meta):
    frames = []
    arrays = {}
    for j, uid in enumerate(spec["samples"]):
        row = meta[uid]
        f = {"id": uid, "name": row["name"], "index": j, "quality": row["quality"]}
        with np.load(asset(doc, uid + ".npz"), allow_pickle=False) as data:
            rgb = data["rgb"]
            if "cloud_mask" in data:
                mask = data["cloud_mask"]
                layer = overlay(rgb, mask)
            else:
                mask = ((rgb == 0).all(axis=2) | (rgb == 255).all(axis=2)).astype("uint8")
                layer = rgb.copy()
                layer[mask == 1] = [245, 141, 38]
        arrays[uid] = mask
        visual(folder, f, "source", Image.fromarray(rgb))
        visual(folder, f, "layer", Image.fromarray(layer))
        frames.append(f)
    np.savez_compressed(folder / "data.npz", **arrays)
    stats = dict(examined=spec["examined"], eligible=spec["eligible"], selected=len(frames))
    clouds = [
        f["quality"]["cloud_pct"] for f in frames if f["quality"].get("cloud_pct") is not None
    ]
    if clouds:
        stats.update(
            mean_cloud_pct=round(float(np.mean(clouds)), 6),
            max_cloud_pct=max(clouds),
            min_clear_pct=min(f["quality"]["clear_pct"] for f in frames),
            cloud_assessed=len(clouds),
        )
    method = doc["quality_method"]
    return dict(
        revision=method["method"],
        quality_method=method,
        frames=frames,
        stats=stats,
        selection=spec["samples"],
    )


def mask_job(folder, doc, spec, model, meta):
    predict, revision = predictor(spec, model)
    arrays = {}
    frames = []
    for j, uid in enumerate(spec["samples"]):
        a = sample(doc, uid)
        masks, info = predict(uid, a)
        pred = masks.any(axis=0)
        rgb = a["rgb"]
        check(pred.shape == rgb.shape[:2] and pred.dtype == np.bool_, "Output shape mismatch")
        f = {"id": uid, "name": meta[uid]["name"], "index": j, **info}
        if "quality" in meta[uid]:
            f["quality"] = meta[uid]["quality"]
        if "cloud_mask" in a:
            arrays[uid + "_cloud"] = a["cloud_mask"]
            visual(folder, f, "qa", Image.fromarray(overlay(rgb, a["cloud_mask"])))
        layer = rgb.copy()
        if "truth" in a:
            truth = a["truth"]
            valid = np.isfinite(a["s1"][0]) & (a["s2"][2] > 0) & (a["s2"][7] > 0)
            pred = pred & valid
            scored = valid & (truth != -1)
            f.update(water_metrics(pred, truth, valid))
            arrays[uid + "_valid"] = valid
            arrays[uid + "_truth"] = truth
            layer[pred] = [60, 175, 255]
            layer[scored & pred & (truth == 0)] = [235, 95, 62]
            layer[scored & ~pred & (truth == 1)] = [255, 213, 82]
            layer[~valid] = [80, 80, 90]
            reference = rgb.copy()
            reference[truth == 1] = [60, 175, 255]
            reference[~scored] = [80, 80, 90]
            visual(folder, f, "truth", Image.fromarray(reference))
            radar = np.clip((a["s1"][0].astype(float) + 30) * 8, 0, 255)
            visual(folder, f, "sar", Image.fromarray(np.nan_to_num(radar).astype("uint8")))
        else:
            layer[pred] = [32, 223, 183]
        f["pixels"] = int(pred.sum())
        if "boxes_xyxy" in meta[uid]:
            f["reference_boxes"] = len(meta[uid]["boxes_xyxy"])
        visual(folder, f, "source", Image.fromarray(rgb))
        visual(folder, f, "layer", boxed(layer, meta[uid].get("boxes_xyxy", [])))
        arrays[uid] = pred
        if model == "sam3":
            arrays[uid + "_instances"] = masks
        frames.append(f)
    np.savez_compressed(folder / "data.npz", **arrays)
    stats = {
        "images": len(frames),
        "nonempty": sum(f["pixels"] > 0 for f in frames),
        "pixels": sum(f["pixels"] for f in frames),
    }
    if "status" in frames[0]:
        t = {k: sum(f[k] for f in frames) for k in ("tp", "fp", "fn")}
        stats.update(
            scored=sum(f["status"] == "scored" for f in frames),
            empty_union=sum(f["status"] == "empty_union" for f in frames),
            no_valid_labels=sum(f["status"] == "no_valid_labels" for f in frames),
            evaluable_pixels=sum(f["evaluable_pixels"] for f in frames),
            micro_iou=t["tp"] / sum(t.values()) if sum(t.values()) else None,
            **t,
        )
    if model == "sam3" and "instances" in frames[0]:
        stats["instances"] = sum(f["instances"] for f in frames)
    return {"revision": revision, "frames": frames, "stats": stats, "selection": spec["samples"]}


def run(spec, folder):
    doc = dataset(spec["dataset"], spec["version"])
    meta = {r["sample_id"]: r for r in doc["rows"]}
    model = spec["args"]["model"]
    fn = quality_job if spec["operation"] == QUALITY else vector_job if model in EMBED else mask_job
    result = fn(folder, doc, spec, model, meta)
    result.update(metric="benchmark", origin=doc["origin"])
    return result
