"""Install individual add-ons against a verified geonemo-amd-cpu workspace."""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from .platform import validate_core
from .settings import AGENT, BASE, CORE, CPU, LOCAL, LOG, ROOT, RUN, UV


def run(args, cache=None, **kwargs):
    env = os.environ.copy()
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
        env["UV_CACHE_DIR"] = str(cache)
    subprocess.run(args, env=env, check=True, **kwargs)


def install_agent():
    base = LOCAL / "agent"
    cache = base / "cache"
    if not AGENT.is_file():
        run([UV, "venv", "--offline", "--python", "/usr/bin/python3.12", base / "venv"], cache)
    run(
        [
            UV,
            "pip",
            "install",
            "--python",
            AGENT,
            "--only-binary",
            ":all:",
            "--require-hashes",
            "--default-index",
            "https://pypi.org/simple",
            "-r",
            "geoext/pilink/requirements.lock",
        ],
        cache,
    )
    run([UV, "pip", "check", "--python", AGENT], cache)
    run([AGENT, "-B", "-c", "import mcp, pydantic, httpx; print('MCP environment ready')"])


def target(folder, lock, cache, extra=None, hashed=False):
    folder = BASE / folder
    path = ROOT / "geoext" / lock
    digest = hashlib.sha256(path.read_bytes() + str(extra or "").encode()).hexdigest()
    marker = folder / ".versions"
    if folder.exists():
        if not marker.is_file() or marker.read_text().strip() != digest:
            raise ValueError(
                f"Existing runtime differs. Preserve it and use a clean target: {folder.name}"
            )
        return
    folder.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=folder.parent) as tmp:
        stage = Path(tmp) / "runtime"
        cmd = [
            UV,
            "pip",
            "install",
            "--python",
            CPU,
            "--target",
            stage,
            "--no-deps",
            "--only-binary",
            ":all:",
        ]
        run([*cmd, *(["--require-hashes"] if hashed else []), "-r", path], cache)
        if extra:
            run([*cmd, *extra], cache)
        (stage / ".versions").write_text(digest + "\n")
        stage.rename(folder)
    print("Ready", lock, flush=True)


def models(group):
    cache = BASE / "lab/cache"
    if group in ("sam", "models"):
        target("lab/runtime", "lab/runtime.txt", cache)
    if group in ("sam3", "models"):
        target("lab/sam3-runtime", "lab/sam3-runtime.txt", cache)
    if group in ("encoders", "models"):
        target(
            "lab/olmo-runtime",
            "lab/olmo-runtime.txt",
            cache,
            ["--index-url", "https://download.pytorch.org/whl/cpu", "torch==2.9.1+cpu"],
        )
    if group in ("quality", "models"):
        target("lab/quality/packages", "samples/quality-requirements.txt", BASE / "cache/uv-qa")
    if group in ("scene", "models"):
        target("scene/runtime", "scene/requirements.lock", BASE / "cache/uv", hashed=True)
    if group == "annual":
        target("lab/zarr-runtime", "lab/zarr-runtime.txt", cache)


def node():
    name = "node-v22.22.0-linux-x64"
    file = BASE / "downloads" / (name + ".tar.xz")
    file.parent.mkdir(exist_ok=True, parents=True)
    folder = BASE / "node"
    if not file.is_file():
        upstream = CORE / "local/geo/downloads" / file.name
        if upstream.is_file():
            import shutil

            shutil.copyfile(upstream, file)
        else:
            if os.environ.get("CPU_OFFLINE") == "1":
                raise FileNotFoundError(file)
            part = file.with_suffix(".part")
            run(
                [
                    "curl",
                    "-q",
                    "-fsSL",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "--retry",
                    "4",
                    "-o",
                    part,
                    f"https://nodejs.org/dist/v22.22.0/{file.name}",
                ]
            )
            part.replace(file)
    if (
        hashlib.sha256(file.read_bytes()).hexdigest()
        != "9aa8e9d2298ab68c600bd6fb86a6c13bce11a4eca1ba9b39d79fa021755d7c37"
    ):
        raise ValueError("Unexpected Node archive")
    if not folder.is_dir():
        with TemporaryDirectory(dir=BASE) as tmp:
            run(["tar", "-xJf", file, "-C", tmp])
            (Path(tmp) / name).rename(folder)
    os.environ["PATH"] = str(folder / "bin") + ":/usr/bin:/bin"
    run(["node", "--version"])


def npm_ci(work, cache):
    os.environ["npm_config_cache"] = str(cache)
    run(
        [
            "npm",
            "ci",
            "--ignore-scripts",
            "--no-audit",
            "--no-fund",
            "--registry=https://registry.npmjs.org/",
        ],
        cwd=work,
    )


def pi_install():
    import shutil

    from qwenpi import PI, configure
    from qwenpi import ROOT as root

    work = root / "node"
    work.mkdir(exist_ok=True, parents=True)
    for name in ("package.json", "package-lock.json"):
        shutil.copyfile(ROOT / "pi" / name, work / name)
    npm_ci(work, root / "npm-cache")
    configure()
    run([PI, "--version"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "groups",
        nargs="+",
        choices=(
            "agent",
            "models",
            "sam",
            "sam3",
            "quality",
            "scene",
            "encoders",
            "annual",
            "pi",
            "console",
        ),
    )
    args = p.parse_args()
    if os.geteuid() == 0 or not __debug__:
        raise RuntimeError("Run as an unprivileged user without -O.")
    os.umask(0o077)
    os.chdir(ROOT)
    validate_core()
    for folder in (RUN, LOG, BASE / "home", BASE / "lab/runs", BASE / "artifacts"):
        folder.mkdir(parents=True, exist_ok=True)
    for group in args.groups:
        if group == "agent":
            install_agent()
        elif group in ("pi", "console"):
            node()
            if group == "pi":
                pi_install()
            else:
                from .console_build import build

                build()
        else:
            models(group)
    print("Ready", *args.groups)


if __name__ == "__main__":
    main()
