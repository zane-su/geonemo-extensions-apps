"""Prepare local views from completed platform jobs. No detector submission."""

import argparse
import os

from . import BASE, RECORDS, check, current
from .chat_assets import preview
from .overview import generate
from .render import OUT, render


def main():
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("records", nargs="*")
    records = p.parse_args().records
    check(set(records) <= set(RECORDS), "Unknown product")
    for record in records:
        current(record)
        render(record)
    ready = []
    for record in RECORDS:
        if not (BASE / "evidence" / record / "current.json").is_file():
            continue
        try:
            work = current(record)
        except ValueError:
            continue
        if (OUT / record / work.name / "render-receipt.json").is_file():
            ready.append(record)
    check(ready, "Pass a completed record ID such as s2-20261024")
    generate(ready)
    for record in ready:
        preview(record)


if __name__ == "__main__":
    main()
