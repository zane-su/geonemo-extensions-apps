"""One local installation per checkout. No database credentials are required."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "local"
CONFIG = LOCAL / "platform.json"
CORE = (
    Path(json.loads(CONFIG.read_text())["root"])
    if CONFIG.is_file()
    else ROOT.parent / "geonemo-amd-cpu"
).resolve()
SRC = CORE / "geonemo"
REV = "d7d7f93cc6d8f9fb28ed6e3d832c229bd32e9d81"
PLATFORM = CORE / "local/geo"
BASE = LOCAL / "geo"
DATA, RUN, LOG = (BASE / key for key in ("data", "run", "logs"))
PY = PLATFORM / "venv/bin/python"
CPU = PLATFORM / "cpu/bin/python"
UV = PLATFORM / "bin/uv"
AGENT = LOCAL / "agent/venv/bin/python"
ADDR = "127.0.0.1"
API = f"http://{ADDR}:18102"
MCP = f"http://{ADDR}:18202/mcp"
EARTH_API = f"http://{ADDR}:18103"
UI = f"http://{ADDR}:13102"
PI_UI = f"http://{ADDR}:17861"
DATASET = "s2-sample-amd"
EXAMPLES = "amd-examples-v1"
READ_TOOLS = [
    "catalog_list_collections",
    "catalog_search",
    "catalog_get_record",
    "retrieval_list_corpora",
    "retrieval_list_artifacts",
    "retrieval_contracts",
    "retrieval_search",
    "gkb_get_artifact",
]


def basic():
    return dict(
        HOME=str(BASE / "home"),
        PATH="/usr/local/bin:/usr/bin:/bin",
        LANG="C.UTF-8",
        LC_ALL="C.UTF-8",
        TZ="UTC",
        PYTHONUNBUFFERED="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONNOUSERSITE="1",
        PYTHON_DOTENV_DISABLED="1",
        NO_PROXY="*",
        no_proxy="*",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        PROJ_NETWORK="OFF",
        DO_NOT_TRACK="1",
        NEXT_TELEMETRY_DISABLED="1",
        HF_HUB_DISABLE_TELEMETRY="1",
        TOKENIZERS_PARALLELISM="false",
    )


def save(path, data):
    """Publish a complete JSON file or keep the previous version."""
    if path.is_symlink():
        raise ValueError("Unexpected output link")
    with NamedTemporaryFile(
        mode="w", dir=path.parent, prefix="." + path.name + ".", delete=False
    ) as stream:
        stage = Path(stream.name)
        try:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            stage.replace(path)
        finally:
            stage.unlink(missing_ok=True)
