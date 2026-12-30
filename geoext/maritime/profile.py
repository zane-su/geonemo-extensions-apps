"""Delegate requests to the platform's scoped entry point, never to its database."""

from geoext.settings import CORE, basic

from . import BASE


def stdio_config():
    if not (BASE / "enabled").is_file() or not (CORE / "maritimectl.py").is_file():
        raise ValueError("Enable Maritime with maritimectl.py in the platform checkout first.")
    return {
        "command": "/usr/bin/python3.12",
        "args": ["-B", str(CORE / "maritimectl.py"), "mcp"],
        "env": basic(),
        "cwd": str(CORE),
    }


def renderer(sensor):
    from . import PACK

    if str(sensor) not in ("1", "2"):
        raise ValueError("Expected a Sentinel sensor")
    return (
        PACK / f"skills/geonemo-sentinel-{sensor}-vessel-detection/scripts/render_vessel_report.py"
    )
