"""Loopback extension service. Only the five selected GeoNeMo parts are mounted."""

import fcntl
import os

from fastapi import Depends, FastAPI
from geonemo.core.parts import load_parts

from .earth import NAMES
from .earth.api import guard
from .earth.registration import PARTS, prepare, readiness
from .settings import ADDR, API, MCP, REV, RUN


def create():
    prepare()
    registry = load_parts(PARTS, strict=True)

    def local(factories):
        return [
            fn
            for _, fn in sorted(factories, key=lambda x: x[0])
            if fn.__module__.startswith("geoext.")
        ]

    routers = local(registry.routers)
    capabilities = local(registry.capabilities)
    if len(routers) != len(NAMES) + 1 or len(capabilities) != len(NAMES) + 1:
        raise RuntimeError("Unexpected GeoNeMo registry contract")
    app = FastAPI(title="GeoNeMo extensions", docs_url=None, redoc_url=None)
    for hook in routers:
        app.include_router(hook())

    @app.get("/v1/discovery", dependencies=[Depends(guard)])
    def discovery():
        ready = readiness()
        entries = []
        for hook in capabilities:
            row = hook(None).model_dump(mode="json")
            name = row["name"].removeprefix("earth_")
            if name in ready:
                row["available"] = ready[name]
            entries.append(row)
        return {"upstream": REV, "core_api": API, "core_mcp": MCP, "capabilities": entries}

    return app


def main():
    import uvicorn

    os.umask(0o077)
    RUN.mkdir(parents=True, exist_ok=True)
    with (RUN / "api.lock").open("a") as guard_file:
        fcntl.flock(guard_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        uvicorn.run(
            create(), host=ADDR, port=18103, workers=1, proxy_headers=False, access_log=False
        )


if __name__ == "__main__":
    main()
