"""Fetch the rest of the hand-labelled validation split, leaving the pilot unchanged."""

import csv
import os
import re
from concurrent.futures import ThreadPoolExecutor

from geoext.lab import BASE, DATA, WEIGHTS, check, read, save, sha
from geoext.lab.prepare import OCM, SEN1, fetch, hfrepo


def main():
    os.umask(0o077)
    hfrepo(
        OCM,
        WEIGHTS / "ocm",
        [
            "PM_model_OCM_7.97_R_G_NIR_3_smp_edgenext_small.usi_in1k_PT_state.safetensors",
            "PM_model_OCM_7.97_R_G_NIR_3_smp_regnety_004.pycls_in1k_PT_state.safetensors",
        ],
        32000000,
    )
    dest = DATA / "floodplus"
    known = (
        {r["path"]: r["sha256"] for r in read(dest / "sources.json")["files"]}
        if (dest / "sources.json").exists()
        else {}
    )
    old = read(DATA / "flood/sources.json")
    split = old["files"][0]
    manifest = fetch(split["url"], dest / "flood_valid_data.csv", digest=split["sha256"])
    with manifest.open() as fp:
        records = list(csv.reader(fp))
    names = [r[0].removesuffix("_S1Hand.tif") for r in records]
    check(
        len(set(names)) == len(names) == 89 and set(old["ids"]) <= set(names),
        "Unexpected validation list",
    )
    for name, row in zip(names, records, strict=True):
        check(
            re.fullmatch("[A-Za-z-]+_[0-9]+", name)
            and row == [name + "_S1Hand.tif", name + "_LabelHand.tif"],
            "Unexpected source",
        )
    names = [x for x in names if x not in old["ids"]]

    def one(item):
        name, layer = item
        filename = f"{name}_{layer}.tif"
        url = SEN1 + f"data/flood_events/HandLabeled/{layer}/{filename}"
        try:
            digest = known.get(str((dest / filename).relative_to(BASE)))
            f = fetch(url, dest / filename, limit=19000000, digest=digest)
            with f.open("rb") as fp:
                check(f.stat().st_size > 100 and fp.read(2) in (b"II", b"MM"), filename)
            return {
                "path": str(f.relative_to(BASE)),
                "url": url,
                "bytes": f.stat().st_size,
                "sha256": sha(f),
            }
        except OSError as exc:
            print(filename, type(exc).__name__, str(exc)[:80], flush=True)
            return None

    jobs = [(n, layer) for layer in ("S2Hand", "LabelHand", "S1Hand") for n in names]
    with ThreadPoolExecutor(6) as pool:
        files = list(pool.map(one, jobs))
    check(all(files), "Incomplete download. Resume by running this command again")
    save(
        dest / "sources.json",
        {
            "split": "validation",
            "ids": names,
            "excluded_pilot": old["ids"],
            "files": [{**split, "path": str(manifest.relative_to(BASE))}, *files],
        },
    )
    print(len(names), len(files), sum(f["bytes"] for f in files), flush=True)


if __name__ == "__main__":
    main()
