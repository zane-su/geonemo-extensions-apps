"""Save the latest explicitly requested local gallery. No chat transcript is persisted."""

import argparse
import asyncio
from datetime import UTC, datetime

from ..settings import DATASET, save
from . import ART
from .search import search
from .vision import worker


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("topics", nargs="+")
    parser.add_argument("--limit", type=int, default=2)
    args = parser.parse_args()
    try:
        result = await search(args.topics, k=args.limit)
        if result["dataset"] != DATASET or not result["verified"] or result["total"] != 910:
            raise ValueError("Unverified imagery")
        save(
            ART / "showcase.json",
            {
                "at": datetime.now(UTC).isoformat(),
                "event": {"name": "scene_search", "result": result},
            },
        )
        for group in result["groups"]:
            print(group["topic"], "reviewed", group["checked"], "selected", len(group["items"]))
    finally:
        await worker.close()


if __name__ == "__main__":
    asyncio.run(main())
