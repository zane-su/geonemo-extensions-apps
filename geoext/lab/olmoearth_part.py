"""Local olmoearth CLI and GeoNeMo service bindings."""

from .commands import command


def register(registry):
    from geoext.earth import register_online

    register_online(registry, "olmoearth")
    registry.add_cli(command("olmoearth"))
