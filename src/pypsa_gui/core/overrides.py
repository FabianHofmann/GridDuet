"""Read the overrides of a network: its own constraints, and changes to PyPSA's.

PyPSA builds the optimization from a specification in YAML. An override is a patch for
it, which the network stores and each optimization applies. It is no code: PyPSA reads
its expressions with a grammar of their own, so an agent can write them safely.
"""

import difflib
import re
from typing import Any, Literal, TypedDict

import pypsa
import yaml
from pypsa.components.types import all_components

from pypsa_gui.core.grid import Json

LIST = re.compile(r"\[?'?\w+'?(?:, '?\w+'?){9,}\]?")
"""A list of names in a message of PyPSA, which can have hundreds."""


class ProposedOverride(TypedDict):
    name: str
    kind: Literal["added", "changed", "removed"]
    definition: str
    """As YAML. For a removed one, what it was."""


def patches(n: pypsa.Network) -> dict[str, Json]:
    """The overrides by their name, in the order in which they apply."""
    return dict(n.optimize.overrides)


class Dumper(yaml.SafeDumper):
    """Writes a list such as the dimensions in one line, as people do."""


def _in_one_line(dumper: yaml.SafeDumper, items: list[Any]) -> yaml.Node:
    return dumper.represent_sequence("tag:yaml.org,2002:seq", items, flow_style=True)


Dumper.add_representer(list, _in_one_line)


def to_yaml(content: Any) -> str:
    # Views break long lines themselves.
    return yaml.dump(
        content, Dumper=Dumper, sort_keys=False, allow_unicode=True, width=10_000
    )


def compare(old: pypsa.Network, new: pypsa.Network) -> list[ProposedOverride]:
    before, after = patches(old), patches(new)
    found: list[ProposedOverride] = []
    for name, patch in after.items():
        if name not in before:
            found.append({"name": name, "kind": "added", "definition": to_yaml(patch)})
        elif patch != before[name]:
            found.append(
                {"name": name, "kind": "changed", "definition": to_yaml(patch)}
            )
    for name, patch in before.items():
        if name not in after:
            found.append(
                {"name": name, "kind": "removed", "definition": to_yaml(patch)}
            )
    return found


def changes(old: pypsa.Network, new: pypsa.Network) -> list[str]:
    """What differs, in words."""
    words = {"added": "New", "changed": "Changed", "removed": "Without the"}
    found = [
        f"{words[o['kind']]} custom constraint {o['name']}" for o in compare(old, new)
    ]
    for parameter, (plural, column) in columns(new).items():
        # What comes or goes with its component is no change of its own.
        rows = old.c[plural].static.index.intersection(new.c[plural].static.index)
        before, after = (
            n.c[plural].static.reindex(index=rows, columns=[column]).astype(object)
            for n in (old, new)
        )
        if not before.equals(after):
            found.append(f"Other values of {parameter}")
    return found


def columns(n: pypsa.Network) -> dict[str, tuple[str, str]]:
    """The parameters that overrides read from an own column of the components.

    By their name, with the plural of the type and the name of the column.
    """
    found = {}
    for patch in patches(n).values():
        for name, entry in (patch.get("parameters") or {}).items():
            if not isinstance(entry, dict):
                continue
            plural = max(
                (p for p in all_components if name.startswith(f"{p}_")),
                key=len,
                default=None,
            )
            if plural is None:
                continue
            column = name.removeprefix(f"{plural}_").removesuffix("_given")
            if column not in n.c[plural].defaults.index:
                found[name] = plural, column
    return found


def readable(error: Exception) -> str:
    """A message of PyPSA with the closest names instead of all that exist."""
    text = str(error)
    lists = LIST.findall(text)
    if not lists:
        return text
    names = {name for found in lists for name in re.findall(r"\w+", found)}
    short = LIST.sub("…", text)
    quoted = re.findall(r"'(\w+)' not found", short) or [
        word for word in re.findall(r"'(\w+)'", short) if word not in names
    ]
    close = [
        match
        for word in quoted
        for match in difflib.get_close_matches(word, sorted(names), 3)
    ]
    lines = [line for line in short.splitlines() if not line.strip().endswith(": …")]
    if close and "Did you mean" not in short:
        lines.append(f"Did you mean {', '.join(dict.fromkeys(close))}?")
    return "\n".join(lines)
