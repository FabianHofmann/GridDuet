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
        names = [split(name).name for name in names]
        if len(set(names)) > 1:
            return names
    return [""] * len(paths)


def in_file(path: str | None) -> Pathway:
    """What the name of the file says, and its folder if that is only a year."""
    if not path:
        return Pathway(None, "")
    found = split(PurePath(path).stem)
    folder = PurePath(path).parent.parts[::-1]
    years = [int(part) for part in folder if YEAR.fullmatch(part)]
    return found._replace(year=years[0]) if years and found.year is None else found


def pathways_of(networks: Sequence[Opened]) -> list[Pathway]:
    """What was set, or else what the names, the files or the workflows say.

    All open networks count, because a name that several have does not tell them apart.
    Those that were set count for the others as if they were not.
    """
    guesses = guess(networks)
    return [
        set_by_hand(each.notes) or one
        for each, one in zip(networks, guesses, strict=True)
    ]


def guess(networks: Sequence[Opened]) -> list[Pathway]:
    names = Counter(each.name for each in networks)
    found: list[Pathway] = []
    by_file: dict[int, tuple[str, str]] = {}
    """The run and the rest of the file name, where the name does not say enough."""
    for i, (_, name, path, n) in enumerate(networks):
        own = split(name) if name and names[name] == 1 else Pathway(None, "")
        if own.year is not None:
            found.append(own)
            continue
        run, file = of_workflow(n), in_file(path)
        year = file.year if run.year is None else run.year
        told = (file.name, run.name, own.name)
        if year is None:
            told = (own.name, file.name, run.name)
        found.append(Pathway(year, next(filter(None, told), name or "")))
        if path and year is not None:
            by_file[i] = (run.name, file.name)
    runs = {run for run, _ in by_file.values()}
    # The same in all files says nothing.
    is_same = len({rest for _, rest in by_file.values()}) == 1
    for rest in {rest for _, rest in by_file.values()}:
        same = [i for i, (_, other) in by_file.items() if other == rest]
        labels = [by_file[i][0] for i in same]
        if len(runs) < 2:
            # Scenarios often have a folder each, with the same files in it.
            labels = folders([networks[i].path or "" for i in same])
        for i, label in zip(same, labels, strict=True):
            if label and label.lower() not in rest.lower():
                name = label if is_same else f"{label} {rest}".strip()
                found[i] = found[i]._replace(name=name)
    return found
