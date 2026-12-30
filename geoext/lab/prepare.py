"""Stage public examples, weights and pinned TESSERA reference files without executing downloads."""

import csv
import hashlib
import os
import re
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

from . import BASE, DATA, WEIGHTS, check, read, save, sha

HF = "https://huggingface.co/"
TORCHGEO = "datasets/torchgeo/eurosat"
SEN1 = "https://storage.googleapis.com/sen1floods11/v1.1/"
LEVIR = "datasets/duyle2408/LevirShipData"
SAM = "facebook/sam2.1-hiera-tiny"
DINO = "timm/vit_large_patch16_dinov3.sat493m"
OLMO = "allenai/OlmoEarth-v1_2-Nano"
OLMO13 = "allenai/OlmoEarth-v1_3-Base"
SAM3 = "facebook/sam3"
SAM3_ORIGINAL = "3c879f39826c281e95690f02c7821c4de09afae7"
SAM3_SHA = "6d06f0a5f84e435071fe6603e61d0b4cc7b40e0d39d487cfd4d67d8cc11cc14a"
TESSERA = "geotessera/TESSERA-V-2.0-2B-N"
OCM = "NickWright/OmniCloudMask"
REVISIONS = {
    OCM: "66b606a7199bd80b499f8a871930a7d5c7ef94eb",
    OLMO13: "9e9e918a369701c105dde7ef56789b0ff1d47f50",
    SAM3: SAM3_ORIGINAL,
    OLMO: "e1f693ae2a7d5b57871a978e9d09e22d05206747",
    TESSERA: "bd08c90bf56ca6a1e7609a395cd47115fa12f1d8",
    TORCHGEO: "68508cef507a0dca26a913adda91d5fc60b28d89",
    LEVIR: "8bb42dbb865466d02dbbd541e5c7b5b41da0e5f5",
    SAM: "de431c4043854a71d8101e17995dfe596bf101a5",
    DINO: "ce148bd5ed3de1eb75ebdccafcb2c280bb3e8f7c",
}


def fetch(url, file, *, limit=9000000, digest=None, size=None, span=None):
    """Limit downloads, enforce digest when known, and replace only complete files."""
    check(url.startswith("https://") and BASE in file.resolve().parents, "Unexpected destination")
    file.parent.mkdir(exist_ok=True, parents=True)
    if file.is_file():
        check(
            file.stat().st_size <= limit and (size is None or file.stat().st_size == size),
            file.name,
        )
        if digest:
            check(sha(file) == digest, "Local checksum mismatch: " + file.name)
        return file
    check(os.environ.get("CPU_OFFLINE") != "1", f"Missing offline file: {file.name}")
    headers = {"User-Agent": "geonemo-amd-benchmark/1.0"}
    if span:
        headers["Range"] = "bytes={}-{}".format(*span)
    for attempt in range(3):
        tmp = None
        try:
            with urlopen(Request(url, headers=headers), timeout=70) as response:
                if span:
                    check(
                        response.status == 206
                        and response.headers.get("Content-Range", "").startswith(
                            "bytes {}-{}/".format(*span)
                        ),
                        "Invalid byte range",
                    )
                check(response.url.startswith("https://"), "Non-HTTPS redirect")
                check(int(response.headers.get("Content-Length", 0)) <= limit, "File too large")
                with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as fp:
                    tmp = Path(fp.name)
                    while block := response.read(1024 * 1024):
                        check(fp.tell() + len(block) <= limit, "Download exceeds limit")
                        fp.write(block)
                if size is not None:
                    check(tmp.stat().st_size == size, "Incorrect size: " + file.name)
                if digest:
                    check(sha(tmp) == digest, "Checksum mismatch: " + file.name)
                tmp.replace(file)
                return file
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2 + 2 * attempt)
        finally:
            if tmp is not None:
                tmp.unlink(missing_ok=True)


def info(repo):
    uri = repo if repo.startswith("datasets/") else "models/" + repo
    rev = "/revision/" + REVISIONS[repo] if repo in REVISIONS else ""
    url = HF + "api/" + uri + rev + "?blobs=true"
    path = BASE / "sources" / (repo.replace("/", "-") + ".json")
    meta = read(fetch(url, path, limit=12000000))
    check(not meta.get("gated") and meta["id"] == repo.removeprefix("datasets/"), "Wrong dataset")
    check(repo not in REVISIONS or REVISIONS[repo] == meta["sha"], "Revision mismatch")
    return meta["sha"], {s["rfilename"]: s for s in meta["siblings"]}


def one_hf(repo, rev, entry, target, cap=9000000):
    url = HF + repo + "/resolve/" + rev + "/" + quote(entry["rfilename"])
    path = fetch(
        url, target, limit=cap, size=entry["size"], digest=entry.get("lfs", {}).get("sha256")
    )
    if "lfs" not in entry:
        raw = path.read_bytes()
        oid = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest()
        check(oid == entry["blobId"], "Git file mismatch: " + path.name)
    return {
        "path": str(path.relative_to(BASE)),
        "url": url,
        "bytes": path.stat().st_size,
        "sha256": sha(path),
    }


def hfrepo(repo, dest, names, cap):
    rev, entries = info(repo)

    def one(name):
        return one_hf(repo, rev, entries[name], dest / name, cap)

    with ThreadPoolExecutor(3) as pool:
        files = list(pool.map(one, names))
    save(dest / "sources.json", {"repo": repo, "revision": rev, "files": files})


def eurosat():
    hfrepo(
        TORCHGEO,
        DATA / "eurosat100",
        [
            "EuroSAT100.zip",
            *("eurosat-100-" + split + ".txt" for split in ("train", "val", "test")),
        ],
        9000000,
    )


def levir():
    """Two chips per source scene, one with and one without labels. No train/test claim."""
    rev, entries = info(LEVIR)
    labels = [v for k, v in sorted(entries.items()) if k.startswith("All Annotations/")]
    check(
        len(labels) == 3896 and sum(v["size"] > 0 for v in labels) == 1973,
        "Unexpected LEVIR mirror",
    )
    by_scene = {}
    for item in labels:
        name = Path(item["rfilename"]).stem
        check(re.fullmatch(r"GF[16]_[a-zA-Z0-9._-]+", name), "LEVIR file naming changed")
        group = name.rsplit("_", 2)[0]
        by_scene.setdefault(group, {}).setdefault(bool(item["size"]), name)
    groups = [key for key in sorted(by_scene) if len(by_scene[key]) == 2]
    selected = [groups[len(groups) * i // 6] for i in range(6)]
    pairs = [by_scene[g][flag] for g in selected for flag in (False, True)]
    dest = DATA / "levir"

    def one(name):
        label = entries["All Annotations/" + name + ".txt"]
        image = entries["All Images/" + name + ".png"]
        return [
            one_hf(LEVIR, rev, label, dest / (name + ".txt")),
            one_hf(LEVIR, rev, image, dest / (name + ".png")),
        ]

    with ThreadPoolExecutor(4) as pool:
        files = [f for pair in pool.map(one, pairs) for f in pair]
    save(
        dest / "sources.json", {"repo": LEVIR, "revision": rev, "groups": selected, "files": files}
    )


def flood():
    """First two validation records per event from three distinct regions."""
    dest = DATA / "flood"

    def one(rel):
        url = SEN1 + rel
        path = fetch(url, dest / Path(rel).name, limit=19000000)
        return {
            "path": str(path.relative_to(BASE)),
            "url": url,
            "bytes": path.stat().st_size,
            "sha256": sha(path),
        }

    split = one("splits/flood_handlabeled/flood_valid_data.csv")
    with (BASE / split["path"]).open() as fp:
        ids = [row[0].removesuffix("_S1Hand.tif") for row in csv.reader(fp)]
    selected = [
        item
        for region in ("Ghana", "India", "Spain")
        for item in [x for x in ids if x.startswith(region + "_")][:2]
    ]
    check(
        len(selected) == 6 and all(re.fullmatch("[a-zA-Z]+_[0-9]+", s) for s in selected),
        "Check val events",
    )
    rels = [
        f"data/flood_events/HandLabeled/{layer}/{name}_{layer}.tif"
        for name in selected
        for layer in ("LabelHand", "S1Hand", "S2Hand")
    ]
    with ThreadPoolExecutor(4) as pool:
        files = list(pool.map(one, rels))
    save(dest / "sources.json", {"split": "validation", "ids": selected, "files": [split, *files]})


def sam():
    hfrepo(
        SAM,
        WEIGHTS / "sam",
        [
            "model.safetensors",
            "config.json",
            "preprocessor_config.json",
            "processor_config.json",
            "README.md",
        ],
        160000000,
    )


def dinov3():
    hfrepo(DINO, WEIGHTS / "dinov3", ["model.safetensors", "config.json", "README.md"], 1250000000)


def olmo13():
    hfrepo(
        OLMO13,
        WEIGHTS / "olmo-v13-base",
        ["config.json", "LICENSE.txt", "README.md", "weights.pth"],
        790000000,
    )


def encoders():
    hfrepo(
        OLMO,
        WEIGHTS / "olmo-nano",
        ["config.json", "LICENSE.txt", "README.md", "weights.pth"],
        18000000,
    )
    hfrepo(
        TESSERA,
        WEIGHTS / "tessera-nano",
        ["README.md", "model.py", "infer.py", "ckpt/student_nano.pt"],
        5000000,
    )
