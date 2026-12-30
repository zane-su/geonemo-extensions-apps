"""Meta SAM 3. Keep the SAM 2.1 command available for paired comparisons."""

from pathlib import Path
from typing import Annotated

from .commands import execute


def register(registry):
    from geoext.earth import register_online

    register_online(registry, "sam3")
    registry.add_cli(hook)


def hook(cli):
    import typer

    group = cli.group("lab", help="Local model and annual embedding experiments")

    @group.command("sam3")
    def sam3(
        image: Annotated[
            Path | None, typer.Option(exists=True, dir_okay=False, resolve_path=True)
        ] = None,
        box: str | None = typer.Option(None, help="x1,y1,x2,y2 in original image pixels"),
        text: str | None = typer.Option(None, help="Short English concept, for example island"),
    ):
        """Run box or text segmentation. Without arguments, compare both modes across five dates."""
        if image is None:
            if box is not None or text is not None:
                raise typer.BadParameter("Specify --image together with a prompt")
            execute("sam3")
        else:
            if (box is None) == (text is None):
                raise typer.BadParameter("Choose exactly one of --box and --text")
            execute(
                "sam3",
                "--image",
                image,
                *(["--text", text] if text is not None else ["--box", box]),
            )
