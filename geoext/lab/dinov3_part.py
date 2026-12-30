"""Local dinov3 CLI and GeoNeMo service bindings."""

from .commands import command


def register(registry):
    from geoext.earth import register_online

    register_online(registry, "dinov3")
    registry.add_cli(command("dinov3"))
