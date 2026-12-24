#!/usr/bin/env python3
# Copyright The Zephyr Project Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check that the quotes in evidence/references.yaml are on the given pages of the documents."""

import re
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent


def simplify(text: str) -> str:
    """Leave out what only formats the text: HTML tags, table borders, emphasis and spaces."""
    return re.sub(r"<!--.*?-->|<[^>]+>|[\s|*_`]", "", text, flags=re.DOTALL)


def main() -> int:
    content = yaml.safe_load((HERE.parent / "evidence" / "references.yaml").read_text())
    pages = {}
    for name, document in content["documents"].items():
        parts = re.split(r"<!-- page (\d+) -->", (HERE / document["markdown"]).read_text())
        pages[name] = {int(n): simplify(t) for n, t in zip(parts[1::2], parts[2::2], strict=True)}
    failures = 0
    for name, entry in content["references"].items():
        if entry.get("figure"):
            print(f"{name}: check {entry['section']} on page {entry['page']} by eye")
            continue
        quote = simplify(entry["quote"])
        document = pages[entry["document"]]
        if quote not in document[entry["page"]]:
            found = [page for page, text in document.items() if quote in text]
            print(f"{name}: not on page {entry['page']}, found on {found or 'no page'}")
            failures += 1
    print(f"{len(content['references'])} references, {failures} wrong")
    return failures != 0


if __name__ == "__main__":
    sys.exit(main())
