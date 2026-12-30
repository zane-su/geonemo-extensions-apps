"""Start only GeoNeMo's admin CLI with the independent, local research profile."""

import os
import sys
from pathlib import Path

from . import SERVER

if __name__ == "__main__":
    os.umask(0o077)
    os.environ.pop("GEONEMO_PARTS", None)
    os.environ["GEONEMO_PARTS_FILE"] = str(Path(__file__).with_name("parts.yaml").resolve())
    if Path(sys.executable) != SERVER:
        os.execv(SERVER, [str(SERVER), "-B", "-m", "geoext.lab", *sys.argv[1:]])
    from geonemo.core.cli import app

    app(args=["lab", *sys.argv[1:]], prog_name="geonemo-services")
