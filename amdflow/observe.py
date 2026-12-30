"""Collect host and amdgpu counters. The two memory views overlap on this APU."""

import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path

DRM = Path("/sys/class/drm/card0/device")


def read_kib(path, fields):
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return {}
    return {
        fields[name]: round(int(value.split()[0]) / 1024, 2)
        for line in lines
        if ":" in line
        for name, value in (line.split(":", 1),)
        if name in fields
    }


def counters(pid=None):
    numbers = read_kib("/proc/meminfo", {"MemAvailable": "avail", "SwapFree": "swap_free"})
    for key, filename in (
        ("vram", "mem_info_vram_used"),
        ("gtt", "mem_info_gtt_used"),
        ("gpu_pct", "gpu_busy_percent"),
    ):
        try:
            numbers[key] = round(
                int((DRM / filename).read_text()) / (1 if key == "gpu_pct" else 1024**2),
                2,
            )
        except (OSError, ValueError):
            pass
    if not pid:
        return numbers
    proc = Path("/proc") / str(pid)
    numbers.update(
        read_kib(
            proc / "status",
            {
                "VmRSS": "rss",
                "RssAnon": "rss_anon",
                "VmHWM": "rss_hwm",
                "VmSwap": "swapped",
            },
        )
    )
    clients = {}
    for info in (proc / "fdinfo").glob("*"):
        try:
            fields = dict(
                line.split(":", 1) for line in info.read_text().splitlines() if ":" in line
            )
            if fields.get("drm-driver", "").strip() != "amdgpu":
                continue
            vals = [fields["drm-resident-" + x].split() for x in ("vram", "gtt")]
            if all(unit == "KiB" for _, unit in vals):
                clients[fields["drm-client-id"]] = [int(v) / 1024 for v, _ in vals]
        except (OSError, KeyError, ValueError, IndexError):
            continue
    if clients:
        vram, gtt = map(sum, zip(*clients.values()))
        numbers.update(
            process_vram=round(vram, 2),
            process_gtt=round(gtt, 2),
            process_resident=round(vram + gtt, 2),
        )
    return numbers


@contextmanager
def monitor(filename, pid=None, interval=0.5):
    rows = []
    started = time.monotonic()
    stop = threading.Event()

    def sample():
        rows.append(dict(s=round(time.monotonic() - started, 3), **counters(pid)))

    def collect():
        while not stop.wait(interval):
            sample()

    sample()
    watcher = threading.Thread(target=collect, daemon=True)
    watcher.start()
    try:
        yield rows
    finally:
        stop.set()
        watcher.join()
        sample()
        # Save all samples and extrema, including the pre/post state.
        filename.parent.mkdir(parents=True, exist_ok=True)
        fields = set().union(*(row.keys() for row in rows)) - {"s"}
        summary = {
            k: (min if k in {"avail", "swap_free"} else max)(row[k] for row in rows if k in row)
            for k in sorted(fields)
        }
        filename.write_text(
            json.dumps(
                {
                    "units": "MiB, except seconds (s) and device utilization (%)",
                    "pid": pid,
                    "extrema": summary,
                    "rows": rows,
                },
                indent=1,
            )
            + "\n"
        )
