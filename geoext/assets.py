"""Download pinned public inputs or import verified local copies. Never download SAM 3."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from .lab import BASE, WEIGHTS, check, prepare, read, save, sha
from .platform import copy_verified
from .scene import CHECKSUM, CONTRACT, REVISION
from .scene import WEIGHTS as CLIP

PINS = read(Path(__file__).parent / "lab/pins.json")
GROUPS = {
    "eurosat": ["eurosat"],
    "levir": ["levir"],
    "flood": ["flood"],
    "sam": ["sam"],
    "sam3": ["sam3"],
    "dinov3": ["dinov3"],
    "olmo13": ["olmo-v13-base"],
    "encoders": ["olmo-nano", "tessera-nano"],
    "quality": ["ocm"],
    "floodplus": ["ocm", "floodplus"],
    "pastis": ["pastis"],
    "cloudsen": ["cloudsen"],
    "scene": ["scene"],
}


def check_sam3(folder):
    names = PINS["sam3"]["authorized_files"]
    for name, (size, expected) in names.items():
        f = folder / name
        check(
            f.is_file() and f.resolve() == f and f.stat().st_size == size and sha(f) == expected,
            f"Invalid authorized SAM 3 input: {name}",
        )
    return names


def import_sam3(source):
    names = PINS["sam3"]["authorized_files"]
    target = WEIGHTS / "sam3"
    if source is None:
        check((target / "sources.json").is_file(), "Pass --sam3-dir with an authorized local copy")
        return
    # Individual input files may be symlinks in an HF snapshot. Resolve locally,
    # verify every digest and create regular files in the extension directory.
    entries = []
    for name, (size, digest) in names.items():
        dest = target / name
        copy_verified((source / name).resolve(strict=True), dest, digest)
        check(dest.stat().st_size == size, "Invalid file size")
        entries.append(dict(path=str(dest.relative_to(BASE)), bytes=size, sha256=digest))
    if not (target / "sources.json").exists():
        save(
            target / "sources.json",
            dict(repo="local-verified-sam3", revision=prepare.SAM3_ORIGINAL, files=entries),
        )


def remoteclip(source):
    if source:
        copy_verified(source / "models/scene" / CLIP.name, CLIP, CHECKSUM)
    elif not CLIP.exists():
        url = f"https://huggingface.co/{CONTRACT['model_repo']}/resolve/{REVISION}/{CLIP.name}"
        with TemporaryDirectory(dir=BASE) as tmp:
            file = prepare.fetch(url, Path(tmp) / CLIP.name, limit=700_000_000, digest=CHECKSUM)
            copy_verified(file, CLIP, CHECKSUM)
    check(
        CLIP.is_file() and CLIP.resolve() == CLIP and sha(CLIP) == CHECKSUM,
        "Invalid RemoteCLIP checkpoint",
    )


def checked(item, source=None):
    if item == "scene":
        check(
            CLIP.is_file() and CLIP.resolve() == CLIP and sha(CLIP) == CHECKSUM,
            "Invalid RemoteCLIP checkpoint",
        )
        return
    pin = PINS[item]
    root = source / "lab" if source else BASE
    folder = root / pin["folder"]
    manifest = folder / "sources.json"
    check(
        folder.resolve() == folder and manifest.is_file() and manifest.resolve() == manifest,
        f"Missing input manifest for {item}",
    )
    if item == "sam3":
        names = check_sam3(folder)
        files = read(manifest)["files"]
        check(
            {e["path"]: (e["bytes"], e["sha256"]) for e in files}
            == {f"weights/sam3/{k}": tuple(v) for k, v in names.items()},
            "SAM 3 source mismatch",
        )
        return
    check(sha(manifest) == pin["manifest_sha256"], f"Input manifest changed for {item}")
    files = read(manifest)["files"]
    check(
        len(files) == pin["files"] and sum(e["bytes"] for e in files) == pin["bytes"],
        "Incomplete input",
    )
    for row in files:
        f = folder / row["name"] if "name" in row else root / row["path"]
        check(
            folder in f.parents
            and f.resolve() == f
            and f.is_file()
            and f.stat().st_size == row["bytes"],
            f"Missing or unexpected file: {f.name}",
        )
        if source:
            copy_verified(f, BASE / f.relative_to(root), row["sha256"])
        else:
            check(sha(f) == row["sha256"], f"Invalid digest for {f.name}")
    if source:
        copy_verified(manifest, BASE / pin["folder"] / "sources.json", pin["manifest_sha256"])


def download(key):
    if key == "quality":
        prepare.hfrepo(
            prepare.OCM,
            WEIGHTS / "ocm",
            [
                "PM_model_OCM_7.97_R_G_NIR_3_smp_edgenext_small.usi_in1k_PT_state.safetensors",
                "PM_model_OCM_7.97_R_G_NIR_3_smp_regnety_004.pycls_in1k_PT_state.safetensors",
            ],
            32000000,
        )
    elif key == "floodplus":
        from .samples.prepare_flood import main

        checked("flood")
        main()
    elif key in ("pastis", "cloudsen"):
        from .samples.prepare_multi import prepare as prepare_series

        prepare_series(key)
    else:
        getattr(prepare, key)()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("items", choices=sorted(GROUPS), nargs="+")
    parser.add_argument(
        "--check", action="store_true", help="Verify installed files without downloads"
    )
    parser.add_argument(
        "--from-geo",
        type=Path,
        help="Import only manifest-listed files from another local/geo folder",
    )
    parser.add_argument("--sam3-dir", type=Path, help="Private, authorized Meta SAM 3 snapshot")
    args = parser.parse_args()
    if args.check and (args.from_geo or args.sam3_dir):
        parser.error("Choose a verification or import operation")
    source = args.from_geo.resolve(strict=True) if args.from_geo else None
    if source and source == BASE.parent:
        parser.error("Use --check for the current installation")
    BASE.mkdir(exist_ok=True, parents=True)
    for key in args.items:
        if not args.check:
            if key == "sam3":
                import_sam3(args.sam3_dir)
            elif key == "scene":
                remoteclip(source)
            elif source:
                for item in GROUPS[key]:
                    checked(item, source)
            elif not all(
                (BASE / PINS[item]["folder"] / "sources.json").is_file() for item in GROUPS[key]
            ):
                download(key)
        for item in GROUPS[key]:
            checked(item)
        print(key, "verified", flush=True)


if __name__ == "__main__":
    main()
