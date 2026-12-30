"""Write eight tiny synthetic RGB inputs. This does not register or publish anything."""

import hashlib
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from geoext.lab import DATA, save


def make(root: Path):
    key = "toy-rgb"
    dest = root / key
    if root.resolve() != root or dest.exists() or dest.is_symlink():
        raise ValueError("Use a new dataset directory. Existing demo data is kept.")
    root.mkdir(mode=0o700, exist_ok=True, parents=True)
    with TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp) / "sample"
        folder.mkdir()
        rows = []
        for i in range(8):
            name = f"pattern-{i:02d}"
            width = 64
            rgb = bytearray()
            for y in range(width):
                for x in range(width):
                    stripe = ((x if i % 2 else y) + i) // 8
                    rgb.extend((30 + 130 * (stripe % 2), 90 + y, 70 + x))
            raw = f"P6\n{width} {width}\n255\n".encode() + rgb
            file = folder / (name + ".ppm")
            file.write_bytes(raw)
            rows.append(
                dict(
                    image=file.name,
                    name=name,
                    sha256=hashlib.sha256(raw).hexdigest(),
                    label="vertical" if i % 2 else "horizontal",
                    split="train" if i < 6 else "val",
                )
            )
        save(folder / "manifest.json", {"dataset": key, "samples": rows})
        folder.rename(dest)
    return dest


if __name__ == "__main__":
    os.umask(0o077)
    print("Created", make(DATA))
