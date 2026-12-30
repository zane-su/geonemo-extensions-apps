"""GeoNeMo PartRegistry commands. Model imports occur only in isolated worker processes."""

import subprocess
from pathlib import Path
from typing import Annotated

from . import CPU, ROOT


def execute(name, *args):
    proc = subprocess.run(
        [CPU, "-B", "-m", "geoext.lab.worker", name, *map(str, args)], cwd=ROOT, check=False
    )
    if proc.returncode:
        raise SystemExit(proc.returncode)


def command(name):
    def hook(cli):
        import typer

        group = cli.group("lab", help="Local model and annual embedding experiments")
        if name == "sam":

            @group.command(name)
            def segment(
                image: Annotated[
                    Path | None, typer.Option(exists=True, dir_okay=False, resolve_path=True)
                ] = None,
                box: str | None = typer.Option(None, help="x1,y1,x2,y2 in original RGB pixels"),
            ):
                """Segment a local RGB image by box. Default runs the five-date island check."""
                if bool(image) != bool(box):
                    raise typer.BadParameter("Provide both --image and --box")
                execute(name, *(["--image", image, "--box", box] if image else []))
        elif name == "dinov3":

            @group.command(name)
            def retrieve(
                image: Annotated[
                    list[Path] | None, typer.Option(exists=True, dir_okay=False, resolve_path=True)
                ] = None,
            ):
                """Encode one or more local RGB images. Default evaluates the two small benchmarks."""
                paths = image or []
                if len(paths) > 32:
                    raise typer.BadParameter("Use up to 32 images per batch")
                execute(name, *[token for p in paths for token in ("--image", p)])
        elif name == "olmoearth":

            @group.command(name)
            def earth(
                sample: Annotated[
                    Path | None, typer.Option(exists=True, file_okay=False, resolve_path=True)
                ] = None,
                chip: str | None = typer.Option(None, help="Five local S2 passes at row,column"),
                version: str | None = typer.Option(
                    None, help="1.3 Base (default) or 1.2 Nano for --chip"
                ),
                joint: bool = typer.Option(
                    False, "--joint", help="Fuse the five local dates with v1.3"
                ),
            ):
                """Compute local features with --chip or read the separate cached annual product."""
                if chip is None:
                    if version is not None or joint:
                        raise typer.BadParameter("--version and --joint require --chip")
                    execute(name, *(["--sample", sample] if sample else []))
                    return
                if (
                    sample is not None
                    or version not in (None, "1.2", "1.3")
                    or (joint and version == "1.2")
                ):
                    raise typer.BadParameter("Use --chip with 1.2 or 1.3. --joint requires 1.3")
                execute(
                    name,
                    "--chip",
                    chip,
                    "--version",
                    version or "1.3",
                    *(["--joint"] if joint else []),
                )
        else:

            @group.command(name)
            def annual(
                sample: Annotated[
                    Path | None, typer.Option(exists=True, file_okay=False, resolve_path=True)
                ] = None,
                chip: str | None = typer.Option(
                    None, help="Local Sentinel-2 row,column, e.g. 6528,9344"
                ),
            ):
                """Read annual windows, or run a local Nano encoder over five dates with --chip."""
                if chip is not None:
                    if sample is not None:
                        raise typer.BadParameter("Use only one of --chip or --sample")
                    execute(name, "--chip", chip)
                    return
                execute(name, *(["--sample", sample] if sample else []))

    return hook
