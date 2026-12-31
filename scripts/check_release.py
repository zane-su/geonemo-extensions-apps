#!/usr/bin/env python3
"""Check the staged source snapshot or a clean source archive. No network access."""

from __future__ import annotations

import ast
import hashlib
import json
import re
import subprocess
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

from snapshot import identity

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = {
    "docs",
    "geoext",
    "LICENSES",
    "scripts",
    "tests",
    "validation",
    "examples",
    "pi",
    "piweb",
    "amdflow",
}
TOP = {
    "README.md",
    "README.zh-CN.md",
    "LICENSE",
    "NOTICE",
    "SECURITY.md",
    "THIRD_PARTY.md",
    "CONTRIBUTING.md",
    ".gitignore",
    ".gitattributes",
    "ruff.toml",
    "appctl.py",
    "qwenpi.py",
    "qwen4.py",
}
KINDS = {
    ".txt",
    ".json",
    ".lock",
    ".sha256",
    ".py",
    ".sh",
    ".md",
    ".in",
    ".sql",
    ".js",
    ".mjs",
    ".ts",
    ".tsx",
    ".css",
    ".svg",
    ".html",
    ".yaml",
}
SECRET = re.compile(
    r"-----BEGIN [\w ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|hf_)[A-Za-z0-9_]{24,}"
    r"|https?://[^/\s:@]+:[^/\s@]+@|(?:[?&])(?:sig|access_token|X-Amz-Signature)="
    r"|/(?:home|Users)/[^/\s]+/"
)


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def snapshot():
    if (ROOT / ".git").exists():

        def git(*args):
            return subprocess.check_output(["git", "-C", ROOT, *args])

        items = git("ls-files", "-s", "-z").decode().split("\0")
        for item in filter(None, items):
            meta, name = item.split("\t", 1)
            mode, sha, stage = meta.split()
            require(mode in ("100644", "100755") and stage == "0", f"Invalid entry {name}")
            yield name, git("cat-file", "blob", sha)
    else:
        require(
            not any((ROOT / p).exists() for p in ("local", "output", "geonemo", "node_modules")),
            "Use a clean source archive without runtime data",
        )
        for path in ROOT.rglob("*"):
            require(not path.is_symlink(), f"Unexpected symlink {path.name}")
            if path.is_file():
                require(path.stat().st_size < 512 * 1024, f"Large file: {path.name}")
                yield path.relative_to(ROOT).as_posix(), path.read_bytes()


def main():
    entries = dict(snapshot())
    require(TOP <= entries.keys(), "Missing release files. Stage the intended sources first.")
    links = 0
    screenshots = {}
    for name, content in entries.items():
        path = PurePosixPath(name)
        if path.parent == PurePosixPath("docs/screenshots") and path.suffix == ".png":
            require(
                len(content) < 512 * 1024 and content.startswith(b"\x89PNG\r\n\x1a\n"),
                f"Invalid screenshot {name}",
            )
            screenshots[name] = hashlib.sha256(content).hexdigest()
            continue
        require(
            name in TOP or (path.parts[0] in PUBLIC and path.suffix in KINDS),
            f"Unexpected file {name}",
        )
        require(len(content) < 512 * 1024 and b"\0" not in content, f"Large or binary file {name}")
        text = content.decode("utf-8")
        require(not SECRET.search(text), f"Check for machine-specific or private data in {name}")
        if name.endswith(".json"):
            json.loads(text)
        if not name.endswith(".md"):
            continue
        for ref in re.findall(r"\[[^\]\n]+\]\(([^)\n]+)\)", text):
            url = urlsplit(ref)
            if url.scheme or not url.path:
                continue
            target = (ROOT / path.parent / unquote(url.path)).resolve()
            rel = target.relative_to(ROOT).as_posix()
            require(
                rel in entries or any(p.startswith(rel + "/") for p in entries),
                f"Broken link {name} -> {ref}",
            )
            if url.fragment and rel.endswith(".md"):
                headings = re.findall(r"(?m)^#{1,6} +(.+)$", entries[rel].decode())
                anchors = {re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings}
                require(unquote(url.fragment) in anchors, f"Missing heading {name} -> {ref}")
            links += 1

    # Only reviewed captures are allowed in the source archive.
    expected = "".join(f"{screenshots[n]}  {n}\n" for n in sorted(screenshots)).encode()
    require(
        expected and entries.get("docs/screenshots.sha256") == expected,
        "Screenshot set changed. Review the images and docs/screenshots.sha256.",
    )
    # Keep the complete integration run tied to the revision that produced it.
    report = entries["validation/ryzen-ai-max-395.json"]
    summary = json.loads(report)
    release = json.loads(entries["validation/release.json"])
    require(
        release["integration_report_sha256"] == hashlib.sha256(report).hexdigest(),
        "Integration report changed. Review the baseline for this release.",
    )
    tree = ast.parse(entries["geoext/settings.py"])
    rev = next(
        ast.literal_eval(row.value)
        for row in tree.body
        if isinstance(row, ast.Assign)
        and isinstance(row.targets[0], ast.Name)
        and row.targets[0].id == "REV"
    )
    require(summary["upstream"] == rev, "Upstream source changed")
    require(
        release["source_sha256"] == identity(entries.items()),
        "Release checks refer to different code. Rerun the affected tests.",
    )
    require(
        sum(v["size"] for v in summary["datasets"].values()) == 546
        and sum(v["labeled"] for v in summary["datasets"].values()) == 543
        and all(
            v["catalog_receipts"] == v["size"] and v["rebuild_matched"]
            for v in summary["datasets"].values()
        ),
        "Review active dataset receipts and independent rebuild",
    )
    scenes = summary["scenes"]
    require(
        all(scenes[k] == 910 for k in ("chips", "verified", "remoteclip", "dinov3"))
        and scenes["max_pixel_error"] == 0,
        "Chip audit failed",
    )
    for group, count in (("packs", 5), ("samples", 6), ("pixels", 5)):
        result = summary["acceptance"][group]
        require(
            (result["tools"], result["skills"], len(result["jobs"])) == (15, 7, count),
            "Incomplete acceptance group: " + group,
        )
        for n, row in enumerate(result["jobs"], 1):
            require(all(0 < i < n for i in row["parents"]), "Invalid dependency order")
    require(
        len(summary["pixels"]["trials"]) == 2
        and all(t["replay_max_abs"] < 1e-5 for t in summary["pixels"]["trials"]),
        "Pixel replay inconsistent",
    )
    require(
        set(summary["pi"]) == {"lora", "fastflow"}
        and all(
            v["read_only_no_new_jobs"]
            and v["parents_match"]
            and v["followup_named_inputs"]
            and v["turns"][-1]["read_only"]
            and len(v["turns"]) == 2
            for v in summary["pi"].values()
        ),
        "Pi lineage or read-only check missing",
    )
    require(
        {s["sensor"] for s in summary["maritime"]} == {"sentinel-1", "sentinel-2"}
        and all(
            s["table_verified"] and s["all_source_pixels_verified"] for s in summary["maritime"]
        ),
        "Both vessel detectors and reports must be checked",
    )
    require(
        all(
            summary["browser"].get(k)
            for k in (
                "pi",
                "samples",
                "gallery",
                "change",
                "sam",
                "sam3",
                "dinov3",
                "olmoearth",
                "tessera",
                "match",
                "water",
                "benchmark",
                "maritime",
                "examples",
                "port_s2-20261024",
                "port_s1-20261020",
            )
        ),
        "Incomplete browser checks",
    )
    print(
        f"Release OK. {len(entries)} files ({len(screenshots)} screenshots), {sum(map(len, entries.values()))} bytes, {links} internal links. Runtime and validation verified."
    )


if __name__ == "__main__":
    main()
