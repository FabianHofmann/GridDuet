"""The year and the pathway that a whole network stands for.

Many models have a network of its own for each year of each pathway, such as
`early_2030`. Its file name says which one it is, and a note beside the network can say
it better.
"""

import re
from collections.abc import Mapping
from pathlib import PurePath
from typing import Any, NamedTuple, cast

import pypsa

from gridduet.core.grid import Json

NOTE = "pathway"
YEAR = re.compile(r"(?<!\d)(?:19|20|21)\d\d(?!\d)")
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
    # A weather year or a date comes first, if there is one.
    last = found[-1]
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


def pathway_of(
    notes: Mapping[str, Any], name: str, path: str | None, n: pypsa.Network
) -> Pathway:
    """What was set, or else what its name, its file or its workflow says."""
    known = notes.get(NOTE)
    if isinstance(known, dict):
        year, chosen = known.get("year"), known.get("name")
        is_year = isinstance(year, int) and FIRST <= year <= LAST
        return Pathway(year if is_year else None, str(chosen or ""))
    texts = [name, *([PurePath(path).stem] if path else [])]
    guesses = [split(text) for text in texts]
    written = of_workflow(n)
    guess = next((one for one in guesses if one.year is not None), guesses[0])
    year = guess.year if guess.year is not None else written.year
    return Pathway(year, guess.name or written.name)
