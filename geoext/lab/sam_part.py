"""Local sam CLI and GeoNeMo service bindings."""

from .commands import command


def register(registry):
    from geoext.earth import register_online

    register_online(registry, "sam")
    registry.add_cli(command("sam"))
