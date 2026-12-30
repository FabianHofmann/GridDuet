"""What is selected: groups, composites and components, with all they stand for.

The items that were picked are kept, so that each can be taken out again. The components
follow from them. A group that gets another member while it is selected has it selected.
"""

from collections.abc import Callable, Iterable
from typing import Any, Literal, TypedDict

import pypsa

from gridduet.core import grid, groups
from gridduet.core.catalogue import ComponentType
from gridduet.core.groups import Member


class Selected(TypedDict):
    type: ComponentType
    name: str


class SelectedGroup(TypedDict):
    group: str
    label: str


class Selection(TypedDict):
    selection: list[Selected]
    """All selected components, each of them once."""
    selected_groups: list[SelectedGroup]
    """The groups and composites that were picked as a whole."""
    selected_components: list[Selected]
    """The components that were picked one by one."""


Mode = Literal["replace", "add", "remove", "toggle"]
Label = tuple[str, str]
"""A group and one of its labels."""


Rename = tuple[str, str, str]
"""A component type or an added group, the old name and the new one."""


def nothing() -> Selection:
    return {"selection": [], "selected_groups": [], "selected_components": []}


def refs(members: Iterable[Member]) -> list[Selected]:
    return [{"type": t, "name": name} for t, name in members]  # type: ignore[typeddict-item]


def keys(selected: Iterable[Selected]) -> dict[Member, None]:
    """A set that keeps the order."""
    return {(ref["type"], ref["name"]): None for ref in selected}


def labels(selected: Iterable[SelectedGroup]) -> dict[Label, None]:
    return {(one["group"], one["label"]): None for one in selected}


def reader(n: pypsa.Network) -> Callable[[Label], list[Member]]:
    """The members of labels. Those of one group are found only once."""
    known: dict[str, dict[str, list[Member]]] = {}

    def read(label: Label) -> list[Member]:
        group, name = label
        if group not in known:
            exists = groups.exists(n, group)
            known[group] = groups.members(n, group) if exists else {}
        return known[group].get(name, [])

    return read


def build(
    members: Callable[[Label], list[Member]],
    picked: Iterable[Label],
    singles: Iterable[Member],
) -> Selection:
    picked, singles = list(picked), list(singles)
    found = dict.fromkeys(ref for label in picked for ref in members(label))
    return {
        "selection": refs(found | dict.fromkeys(singles)),
        "selected_groups": [{"group": g, "label": name} for g, name in picked],
        "selected_components": refs(singles),
    }


def change(
    n: pypsa.Network,
    old: Selection,
    new_groups: Iterable[Label],
    new_components: Iterable[Member],
    mode: Mode,
) -> Selection:
    """Select something else, or add items to a selection or take them out."""
    members = reader(n)
    changed = dict.fromkeys(new_groups)
    singles = dict.fromkeys(new_components)
    if mode == "replace":
        return build(members, changed, singles)
    picked = labels(old["selected_groups"])
    alone = keys(old["selected_components"])
    selected = keys(old["selection"])
    if mode == "toggle":

        def is_in(label: Label) -> bool:
            # A composite is one element, however its parts were selected.
            parts = members(label) if label[0] == groups.COMPOSITE else []
            return label in picked or (bool(parts) and selected.keys() >= set(parts))

        all_in = all(map(is_in, changed)) and selected.keys() >= singles.keys()
        mode = "remove" if all_in else "add"
    if mode == "add":
        return build(members, picked | changed, alone | singles)

    # Taking out a group leaves what was picked beside it. A composite is one element.
    out = set(singles)
    for label in changed:
        if label not in picked or label[0] == groups.COMPOSITE:
            out |= set(members(label))
    kept: dict[Label, None] = {}
    for label in picked:
        if label in changed:
            continue
        # Without one of its composites, the others of a type are still whole.
        is_kind = label[0] == groups.KIND and not out.isdisjoint(members(label))
        names = groups.of_kind(n, label[1]) if is_kind else []
        for one in [(groups.COMPOSITE, name) for name in names] or [label]:
            inside = members(one)
            if out.isdisjoint(inside):
                kept[one] = None
            else:
                # Without one of its members, it is no whole group any more.
                alone |= dict.fromkeys(inside)
    return build(members, kept, [ref for ref in alone if ref not in out])


def follow(n: pypsa.Network, old: Selection) -> Selection:
    """What is left of a selection after the network has changed."""
    members = reader(n)
    picked = labels(old["selected_groups"])
    kept = [label for label in picked if members(label)]

    def existing(selected: list[Selected]) -> dict[Member, None]:
        names = {ref["type"]: set(grid.names(n, ref["type"])) for ref in selected}
        return {(t, name): None for t, name in keys(selected) if name in names[t]}  # type: ignore[index]

    alone = existing(old["selected_components"])
    if len(kept) < len(picked):
        # Without the group, its members are still selected.
        rest = {ref for label in kept for ref in members(label)}
        alone |= {ref: None for ref in existing(old["selection"]) if ref not in rest}
    return build(members, kept, alone)


def rename(old: Selection, change: Rename) -> None:
    """Follow a new name. That of a component can be the label of a group as well."""
    kind, name, new_name = change
    for ref in (*old["selection"], *old["selected_components"]):
        if (ref["type"], ref["name"]) == (kind, name):
            ref["name"] = new_name
    for one in old["selected_groups"]:
        is_of = kind in (one["group"], groups.BUILT_IN.get(one["group"]))
        if is_of and one["label"] == name:
            one["label"] = new_name


def rename_in(value: Any, change: Rename) -> Any:
    """A copy of any JSON in which components and composites have their new name."""
    kind, name, new_name = change
    if isinstance(value, list):
        return [rename_in(one, change) for one in value]
    if not isinstance(value, dict):
        return value
    of_kind = groups.COMPOSITE_TYPE if kind == groups.COMPOSITE else kind
    if (value.get("type"), value.get("name")) == (of_kind, name):
        return value | {"name": new_name}
    found = {key: rename_in(one, change) for key, one in value.items()}
    if isinstance(patch := found.get(kind), dict):
        # A stage of a workflow has values by component, attribute and name.
        found[kind] = {
            attribute: {
                new_name if key == name else key: one for key, one in by.items()
            }
            if isinstance(by, dict)
            else by
            for attribute, by in patch.items()
        }
    return found


def reverse(renames: list[Rename]) -> list[Rename]:
    return [(kind, new, old) for kind, old, new in reversed(renames)]


def loose(n: pypsa.Network, chosen: Selection) -> tuple[list[str], list[Selected]]:
    """The composites that are selected as one element, and the other components.

    A composite counts as one if it was picked, alone or with all of its type, or if all
    of its parts were, one by one. But
    members of another group, such as hydrogen, show what these do.
    """
    instances = groups.instances(n)
    picked = {
        one["label"]
        for one in chosen["selected_groups"]
        if one["group"] == groups.COMPOSITE
    }
    kinds = {
        one["label"] for one in chosen["selected_groups"] if one["group"] == groups.KIND
    }
    picked |= {name for name, (kind, _) in instances.items() if kind in kinds}
    alone = keys(chosen["selected_components"])
    for name in picked & instances.keys():
        alone |= dict.fromkeys(instances[name][1])
    whole = {
        name: parts
        for name, (_, parts) in instances.items()
        if parts and alone.keys() >= set(parts)
    }
    covered = {ref for parts in whole.values() for ref in parts}
    others = [ref for ref in keys(chosen["selection"]) if ref not in covered]
    return list(whole), refs(others)
