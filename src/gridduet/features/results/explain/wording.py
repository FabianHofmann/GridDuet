"""How the explanations write numbers, times and lists."""

from collections.abc import Iterable, Sequence
from typing import Any, TypedDict

import pandas as pd

from gridduet.core.grid import snapshot_label
from gridduet.core.selection import Selected

SAME = 0.005
"""Prices that differ by less count as equal."""


class Finding(TypedDict):
    text: str
    components: list[Selected]
    """Those that the text names."""


def money(value: float) -> str:
    return f"{value + 0.0:,.2f}"


def when(snapshot: Any) -> str:
    """The month, day and hour, as the charts write it."""
    if isinstance(snapshot, tuple):
        return " ".join(when(level) for level in snapshot)
    if isinstance(snapshot, pd.Timestamp):
        return f"{snapshot:%m-%d %H:%M}"
    return snapshot_label(snapshot)


def size(value: float) -> str:
    digits = 0 if abs(value) >= 100 else 1 if abs(value) >= 10 else 2
    text = f"{round(value, digits) + 0.0:,.{digits}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def listed(items: Sequence[str], most: int = 3) -> str:
    shown = list(items[:most])
    if len(items) > most:
        shown.append(f"{len(items) - most} more")
    return shown[0] if len(shown) == 1 else f"{', '.join(shown[:-1])} and {shown[-1]}"


def same(a: float, b: float) -> bool:
    return abs(a - b) <= max(SAME, 0.01 * abs(b))


def finding(text: str, refs: Iterable[tuple[str, str]] = ()) -> Finding:
    unique = dict.fromkeys(refs)
    return {"text": text, "components": [{"type": t, "name": n} for t, n in unique]}
