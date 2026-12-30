"""Fetch bounded, deterministic subsets of two pinned public benchmarks. Python CPU environment."""

import argparse
import concurrent.futures
import hashlib
import http.client
import json
import os
import re
import time
import urllib.request
from collections import defaultdict

from geoext.lab import DATA, check, read, save, sha

SOURCES = {
    "pastis": (
        "IGNF/PASTIS-HD",
        "094ef818db3e826ac5ed611cd2ca11106fac7ed3",
        "etalab-2.0",
    ),
    "cloudsen": (
        "isp-uv-es/CloudSEN12Plus",
        "2bcd2e9d1a16f8986e8eed6df893f92cd5bca155",
        "cc0-1.0",
    ),
}
SENSORS = ["S2", "S1A", "S1D"]


def get(url, start=None, length=None):
    check(os.environ.get("CPU_OFFLINE") != "1", "Required offline input not found")
    for retry in range(5):
        try:
            headers = {} if start is None else {"Range": f"bytes={start}-{start + length - 1}"}
            with urllib.request.urlopen(
                urllib.request.Request(url, headers=headers), timeout=95
            ) as res:
                if start is not None:
                    check(
                        res.status == 206
                        and res.headers["Content-Range"].startswith(
                            f"bytes {start}-{start + length - 1}/"
                        ),
                        "unexpected byte range",
                    )
                data = res.read((length or 80_000_000) + 1)
                check(
                    0 < len(data) <= 80_000_000 and (length is None or len(data) == length),
                    "truncated download",
                )
                return data
        except (OSError, ValueError, EOFError, http.client.HTTPException) as e:
            if retry == 4:
                raise
            print("Retry", retry + 1, url.split("/")[-1], type(e).__name__, flush=True)
            time.sleep(2**retry)


def selected(groups, n):
    # Independent of labels, clouds and dates. Keep all observations at the sampled locations.
    for k in sorted(groups):
        yield from sorted(groups[k], key=lambda i: hashlib.sha256(f"geo-v1-{i}".encode()).digest())[
            :n
        ]


def prepare(key):
    repo, rev, license_name = SOURCES[key]
    root = DATA / key
    root.mkdir(parents=True, exist_ok=True)
    url = f"https://huggingface.co/datasets/{repo}/resolve/{rev}/"

    def fetch(job):
        local, remote, start, length = job
        path = root / local
        path.parent.mkdir(exist_ok=True, parents=True)
        sidecar = path.with_suffix(path.suffix + ".sha256")
        if not (path.is_file() and sidecar.is_file() and sha(path) == sidecar.read_text()):
            data = get(url + remote, start, length)
            if local.endswith(".npy"):
                check(data.startswith(b"\x93NUMPY"), "invalid npy")
            if local.endswith(".jp2"):
                check(
                    data[4:8] == b"jP  " and data[-2:] == b"\xff\xd9",
                    "invalid jp2 segment",
                )
            tmp = path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
            sidecar.write_text(sha(path))
        return dict(
            name=local,
            remote=remote,
            offset=start,
            bytes=path.stat().st_size,
            sha256=sha(path),
        )

    def whole(remote):
        return remote, remote, None, None

    groups = defaultdict(set)
    jobs = []
    if key == "pastis":
        info = fetch(whole("metadata.geojson"))
        files = [info]
        features = read(root / info["name"])
        check(features["crs"]["properties"]["name"].endswith("::2154"), "unexpected CRS")
        indexed = {}
        for f in features["features"]:
            p = f["properties"]
            groups[p["TILE"], p["Fold"]].add(p["ID_PATCH"])
            indexed[p["ID_PATCH"]] = f
        ids = list(selected(groups, 2))
        check(len(ids) == 40, "expected 2 sites in each of 4 x 5 strata")
        rows = [indexed[i] for i in ids]
        for i in ids:
            jobs.extend(whole(f"DATA_{s}/{s}_{i}.npy") for s in SENSORS)
            jobs.extend(whole(f"ANNOTATIONS/{s}_{i}.npy") for s in ["TARGET", "ParcelIDs"])
    else:
        import pyarrow.parquet as pq

        ids, rows, files = [], [], []
        for split in ("test", "validation"):
            groups.clear()
            archive = f"{split}/{split}_509_high.mlstac"
            info = fetch(whole(f"{split}/metadata.parquet"))
            files.append(info)
            candidates = [
                r
                for r in pq.ParquetFile(root / info["name"]).read(use_threads=False).to_pylist()
                if r["label_type"] == "high" and r["proj_shape"] == 509 and r["split"] == split
            ]
            for r in candidates:
                groups[r["equi_zone"]].add(r["roi_id"])
            keep = list(selected(groups, 3))
            check(not set(ids).intersection(keep), "overlap in validation/test")
            ids.extend(keep)
            selection = sorted(
                [r for r in candidates if r["roi_id"] in keep],
                key=lambda r: r["datapoint_id"],
            )
            check(len(selection) == len(keep) * 5, "expected five dates per site")
            rows.extend(selection)
            header = 10 + selection[0]["metadata_length"]
            raw = get(url + archive, 0, header)
            check(int.from_bytes(raw[2:10], "little") == header - 10, "invalid header")
            offsets = json.loads(raw[10:])
            for r in selection:
                name = r["datapoint_id"]
                check(
                    re.fullmatch(r"[A-Za-z0-9_]+", name)
                    and r["url"].endswith("/" + archive)
                    and offsets[name] == [r["begin"], r["length"]],
                    "metadata/index mismatch",
                )
                jobs.append((name + ".jp2", archive, header + r["begin"], r["length"]))
    print(key, ids, len(jobs), flush=True)
    errors = []
    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        tasks = {pool.submit(fetch, job): job[0] for job in jobs}
        for i, task in enumerate(concurrent.futures.as_completed(tasks), 1):
            try:
                files.append(task.result())
            except Exception as e:
                errors.append((tasks[task], str(e)[:110]))
                print(errors[-1], flush=True)
            if i % 20 == 0:
                print(key, i, len(jobs), flush=True)
    check(not errors, str(errors)[:450])
    save(
        root / "sources.json",
        dict(
            repo=repo,
            revision=rev,
            license=license_name,
            sites=ids,
            rows=rows,
            files=sorted(files, key=lambda r: r["name"]),
        ),
    )
    print(key, len(files), sum(f["bytes"] for f in files), flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("key", choices=SOURCES)
    prepare(p.parse_args().key)
