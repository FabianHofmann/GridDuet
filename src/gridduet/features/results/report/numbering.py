"""Numbers of the sections, figures and tables of a report, and references to them."""

import re
from collections.abc import Iterable
from typing import Any

REFERENCE = re.compile(r"\[@([A-Za-z0-9_-]{1,40})\]")
"""In a text. The page shows the number of the block instead, see `content.tsx`."""


def labels(blocks: Iterable[dict[str, Any]]) -> dict[str, str]:
    """What to call each block that has a number, by its id."""
    found: dict[str, str] = {}
    section, part = 0, 0
    counts = {"Figure": 0, "Table": 0}
    for block in blocks:
        if block["kind"] == "section":
            if block["level"] == 2 and section > 0:
                part += 1
                found[block["id"]] = f"Section {section}.{part}"
            else:
                section, part = section + 1, 0
                found[block["id"]] = f"Section {section}"
        elif block["kind"] == "chart":
            name = "Table" if block["chart"] == "table" else "Figure"
            counts[name] += 1
            found[block["id"]] = f"{name} {counts[name]}"
    return found


def broken(text: str, known: dict[str, str]) -> list[str]:
    """What a text refers to and has no number, for example because it was removed."""
    return [id_ for id_ in dict.fromkeys(REFERENCE.findall(text)) if id_ not in known]


def end_of(section: str, blocks: list[dict[str, Any]]) -> int:
    """Where to add something to a section: before the next one, of any level."""
    start = next(i for i, block in enumerate(blocks) if block["id"] == section) + 1
    rest = enumerate(blocks[start:], start)
    return next((i for i, b in rest if b["kind"] == "section"), len(blocks))
