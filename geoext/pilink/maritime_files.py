"""Data shared by the agent, local renderer and loopback file server. Stdlib only."""

import csv
import hashlib
import json
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from tempfile import NamedTemporaryFile

from geoext.maritime import BASE, COLLECTION, ROOT
from geoext.settings import save

ARCHIVE = ROOT / "output/maritime"
HOME = ROOT / "local/agent/maritime"
RUNS, VIEWS, QUERIES, PREVIEWS = (HOME / s for s in ("runs", "live", "queries", "previews"))
RID = r"s[12]-[0-9]{8}"
UUID = r"[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}"
TOKEN = r"[a-f0-9]{32}"
PUBLIC = re.compile(
    rf"(?:(?:live/)?{RID}/{UUID}/(?:report/(?:report\.html|manifest\.json|overview\.png|"
    r"report\.md|candidate-sheet-[0-9]{3}\.png)|review/(?:port\.png|details-[0-9]{3}\.png|"
    r"chip\.png|candidates\.(?:geojson|csv)|summary\.json))|"
    rf"queries/{TOKEN}/(?:selection\.(?:csv|geojson)|map\.json)|previews/{RID}/(?:full|port)\.webp|"
    r"index\.html|summary\.(?:csv|json)|(?:port|candidates)\.(?:csv|geojson)|SHA256SUMS)"
)


def read(path):
    if path.resolve() != path:
        raise ValueError("Unexpected file link")
    return json.loads(path.read_bytes())


def digest(path):
    if path.resolve() != path:
        raise ValueError("Unexpected file link")
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def folder(path):
    if path.resolve() != path:
        raise ValueError("Unexpected directory link")
    path.mkdir(mode=0o700, exist_ok=True, parents=True)
    return path


def token(data):
    s = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(s.encode()).hexdigest()[:32]


@lru_cache(maxsize=256)
def _cached_digest(path, identity):
    return digest(path)


def checked_file(name):
    """Only published artifacts can cross the boundary. Never serve raw sources or job inputs."""
    if not PUBLIC.fullmatch(name):
        return None
    parts = name.split("/")
    if parts[0] in ("queries", "previews", "live"):
        split = 3 if parts[0] == "live" else 2
        root, relative = HOME.joinpath(*parts[:split]), "/".join(parts[split:])
        files = read(root / "public.json")["files"]
    else:
        root, relative = ARCHIVE, name
        sums = root / "SHA256SUMS"
        if sums.resolve() != sums:
            return None
        if name == "SHA256SUMS":
            return sums if sums.is_file() else None
        files = dict(line.split("  ", 1)[::-1] for line in sums.read_text().splitlines())
    path = root / relative
    if relative not in files or not path.is_file() or path.resolve() != path:
        return None
    info = path.stat()
    stamp = (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)
    if _cached_digest(path, stamp) != files[relative]:
        raise ValueError("Artifact digest mismatch")
    return path


def port_box():
    """Use the same verified WGS84 extent that was used to generate the port rasters."""
    summary = checked_file("summary.json")
    if not summary:
        raise ValueError("Missing verified port extent")
    west, south, east, north = read(summary)["box"]
    if not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
        raise ValueError("Invalid port extent")
    return [west, south, east, north]


def publish(directory, files, **meta):
    save(
        directory / "public.json",
        dict(**meta, files={f: digest(directory / f) for f in files}),
    )


def reference(rid):
    if not re.fullmatch(RID, rid):
        raise ValueError("Bad scene")
    data = read(BASE / "evidence" / rid / "current.json")
    if not re.fullmatch(UUID, data["run_id"]):
        raise ValueError("Bad run")
    return data


def recent_submissions(limit=8):
    """Return only local submission references. Live status always requires MCP."""
    if not RUNS.is_dir() or RUNS.resolve() != RUNS:
        return []
    jobs = []
    for folder in RUNS.iterdir():
        if not re.fullmatch(UUID, folder.name):
            continue
        try:
            path = folder / "ticket.json"
            ticket = read(path)
            rid = ticket["record_id"]
            if not (
                ticket["collection"] == COLLECTION
                and ticket["run_id"] == folder.name
                and re.fullmatch(RID, rid)
                and re.fullmatch(
                    r"(?:qwen|pi)-maritime-" + rid + r"-(?:default|[a-f0-9]{32})",
                    ticket["key"],
                )
            ):
                continue
            submitted = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat(
                timespec="seconds"
            )
            jobs.append({"run_id": folder.name, "record_id": rid, "submitted": submitted})
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return sorted(jobs, key=lambda item: item["submitted"], reverse=True)[:limit]


def publish_selection(query, rows):
    """Export exactly the chosen rows, never truncate to the few shown to the model."""
    uid = token(query)
    directory = folder(QUERIES / uid)
    stem = f"/maritime/queries/{uid}/selection."
    fields = [
        "run_id",
        "record_id",
        "date",
        "sensor",
        "id",
        "lon",
        "lat",
        "confidence",
        "score_type",
        "calibrated",
        "vessel_probability",
        "fishing_probability",
        "estimated_length_m",
        "model",
    ]
    common = {k: query[k] for k in ("run_id", "record_id", "date", "sensor", "model")}
    features = []
    with NamedTemporaryFile(
        "w", encoding="utf-8-sig", newline="", dir=directory, delete=False
    ) as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for d in rows:
            x, y = d["geometry"]["coordinates"]
            row = {**common, **d}
            writer.writerow(dict(**row, lon=x, lat=y))
            features.append(
                {
                    "type": "Feature",
                    "id": d["id"],
                    "geometry": d["geometry"],
                    "properties": {k: v for k, v in row.items() if k != "geometry"},
                }
            )
        draft = Path(stream.name)
    draft.replace(directory / "selection.csv")
    save(
        directory / "selection.geojson",
        {"type": "FeatureCollection", "filters": query, "features": features},
    )
    files = ["selection.csv", "selection.geojson"]
    # Repeating a query must keep any already published map reachable.
    if (
        (directory / "public.json").is_file()
        and "map.json" in read(directory / "public.json")["files"]
        and checked_file(f"queries/{uid}/map.json")
    ):
        files.append("map.json")
    publish(directory, files, query=query)
    return uid, {"csv": stem + "csv", "geojson": stem + "geojson"}
