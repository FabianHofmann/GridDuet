"""The year and the pathway that a whole network stands for.

Many models have a network of its own for each year of each pathway, such as
`early_2030`. Its file name says which one it is, and a note beside the network can say
it better.
"""

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import PurePath
from typing import Any, NamedTuple, cast

import pypsa

from gridduet.core.grid import Json

NOTE = "pathway"
YEAR = re.compile(r"(?<!\d)(?:19|20|21)\d\d(?![\dA-Za-z]|-\d\d-\d\d)")
"""No part of a longer number, a unit such as 2000MW, or a date."""
FIRST, LAST = 1900, 2199
SEPARATORS = " _-,.()[]"


class Pathway(NamedTuple):
    year: int | None
    name: str
    """Empty if nothing tells it."""


def split(text: str) -> Pathway:
    """`early_2030` is the year 2030 of the pathway `early`."""
    found = list(YEAR.finditer(text))
    if not found:
        return Pathway(None, text)
    # A letter before it says something else, as in weather2013, if there are others.
    alone = [one for one in found if not text[: one.start()][-1:].isalpha()]
    last = (alone or found)[-1]
    before = text[: last.start()].rstrip(SEPARATORS)
    after = text[last.end() :].strip(SEPARATORS)
    return Pathway(
        int(last.group()), " ".join(part for part in (before, after) if part)
    )


def of_workflow(n: pypsa.Network) -> Pathway:
    """What PyPSA-Eur and others write into the network."""
    meta = cast(Json, n.meta) if isinstance(n.meta, dict) else {}
    wildcards = meta.get("wildcards")
    run = meta.get("run")
    name = run.get("name") if isinstance(run, dict) else None
    year = wildcards.get("planning_horizons") if isinstance(wildcards, dict) else None
    is_year = YEAR.fullmatch(str(year)) is not None
    return Pathway(
        int(str(year)) if is_year else None, name if isinstance(name, str) else ""
    )


class Opened(NamedTuple):
    """What is known of an open network."""

    notes: Mapping[str, Any]
    name: str | None
    path: str | None
    n: pypsa.Network


def set_by_hand(notes: Mapping[str, Any]) -> Pathway | None:
    known = notes.get(NOTE)
    if not isinstance(known, dict):
        return None
    year, name = known.get("year"), known.get("name")
    is_year = isinstance(year, int) and FIRST <= year <= LAST
    return Pathway(year if is_year else None, str(name or ""))


def folders(paths: Sequence[str]) -> list[str]:
    """The names of the first folders, from the file upwards, that are not all equal."""
    parts = [PurePath(path).parent.parts[::-1] for path in paths]
    for level in range(max(map(len, parts), default=0)):
        names = [each[level] if level < len(each) else "" for each in parts]
        if len(set(names)) > 1:
            return names
    return [""] * len(paths)


def pathways_of(networks: Sequence[Opened]) -> list[Pathway]:
    """What was set, or else what the names, the files or the workflows say.

    All open networks count, because a name that several have does not tell them apart.
    """
    names = Counter(each.name for each in networks)
    found: list[Pathway] = []
    by_file: dict[int, tuple[str, str]] = {}
    """The run and the rest of the file name, where the name does not say enough."""
    for i, (notes, name, path, n) in enumerate(networks):
        known = set_by_hand(notes)
        own = Pathway(None, "")
        if name and names[name] == 1:
            own = split(name)
        if known is not None or own.year is not None:
            found.append(known or own)
            continue
        written = of_workflow(n)
        file = split(PurePath(path).stem) if path else Pathway(None, "")
        year = file.year if written.year is None else written.year
        found.append(Pathway(year, file.name or written.name or own.name or name or ""))
        if path and year is not None:
            by_file[i] = (written.name, file.name)
    runs = {run for run, _ in by_file.values()}
    for rest in {rest for _, rest in by_file.values()}:
        same = [i for i, (_, other) in by_file.items() if other == rest]
        told = [by_file[i][0] for i in same]
        if len(runs) < 2:
            # Scenarios often have a folder each, with the same files in it.
            told = [
                split(x).name for x in folders([networks[i].path or "" for i in same])
            ]
        for i, name in zip(same, told, strict=True):
            if name and name.lower() not in rest.lower():
                # The same in all files says nothing.
                is_enough = len({other for _, other in by_file.values()}) == 1
                label = name if is_enough else f"{name} {rest}".strip()
                found[i] = found[i]._replace(name=label)
    return found
