"""Group networks by the groups of the shown one, if they have none of that name.

So one group is enough to compare many networks, and none of the others is changed.
"""

import weakref
from collections.abc import Iterator
from copy import copy

import pandas as pd
import pypsa

from gridduet.core import groups
from gridduet.core.catalogue import CATALOGUE
from gridduet.core.grid import components
from gridduet.core.parts import copy_network
from gridduet.features.results.facts import Rows, label_rows

TYPES = [type_ for type_ in CATALOGUE if type_ not in groups.NO_MEMBERS]
OF_GROUPS = {"rows", "regions", "labels", "limits", "lent", "lent_members"}
"""What depends on the groups. The statistics do not, and take long."""


def lend(home: Rows, known: Rows, inputs: pypsa.Network) -> Rows:
    """The statistics of another network, with the groups that it lacks.

    Its results can lack a group that its `inputs` have. That one is its own.
    """
    wanted = [
        group
        for group in (*home.regions, *home.labels)
        if group in groups.custom(home.n)
        and not any(has(n, group) for n in (known.n, inputs))
    ]
    if not wanted:
        return known
    if known.lent and known.lent[0]() is home and known.lent[1] == wanted:
        return known.lent[2]
    view = copy(known)
    before = known.lent[2].__dict__ if known.lent else {}
    kept = {k: v for k, v in before.items() if k not in OF_GROUPS | {*known.__dict__}}
    view.__dict__.update(kept)
    view.__dict__.pop("limits", None)
    view.rows, view.regions, view.labels = known.rows, dict(known.regions), known.labels
    # PyPSA's own rules say what belongs to a label, such as a line between two buses.
    n = copy_network(known.n)
    for group in wanted:
        try:
            own = dict(own_labels(home.n, group))
        except ValueError:  # Impossible to resolve, as in a cycle.
            continue
        # The inputs of one scenario still have the labels of each.
        known_labels = list(dict.fromkeys(groups.labels_of(home.n, group)))
        put(own, n, group, known_labels)
        view.lent_members = {
            **view.lent_members,
            group: groups.members(n, group),
        }
        view.rows = view.rows.assign(**{group: label_rows(n, group, view.rows)})
        at_bus = groups.belongs(n, "Bus", group)
        if len(at_bus):
            view.regions[group] = at_bus.reindex(n.buses.index).fillna("")
        else:
            view.labels = [*view.labels, group]
    view.lent = None
    known.lent = (weakref.ref(home), wanted, view)
    return view


def has(n: pypsa.Network, group: str) -> bool:
    """Also a column that is no group yet, such as the country of each bus."""
    tables = (components(n, type_).static for type_ in TYPES)
    return group in groups.custom(n) or any(group in static for static in tables)


def put(
    own: dict[str, pd.DataFrame], n: pypsa.Network, group: str, known: list[str]
) -> None:
    """Label the components of another network as those of the shown one."""
    n.groups.add(group)
    n.groups[group].add(known)
    at_bus = own.pop("Bus", pd.DataFrame(columns=["carrier", "label"]))
    parts = pd.concat(own.values()) if own else at_bus
    is_by_technology = all(map(depends, own.values())) and (
        nunique(parts) > 1 or bool(parts.label.isna().any())
    )
    for type_ in TYPES:
        c = components(n, type_)
        if c.static.empty:
            continue
        names = c.static.index.get_level_values("name")
        carrier = c.static.get("carrier", pd.Series("", c.static.index)).fillna("")
        if type_ == "Bus":
            # If all buses have the same label, it can be that of a country, too.
            is_by_carrier = depends(at_bus) and at_bus.label.nunique() > 1
            by = at_bus.set_index("carrier").label if is_by_carrier else at_bus.label
            given = pd.Series(carrier if is_by_carrier else names, c.static.index)
        elif is_by_technology:
            # A battery can be another type of component there.
            named = parts[parts.carrier != ""].dropna(subset=["label"])
            by_carrier = named.groupby("carrier").label
            others = by_carrier.first()[by_carrier.nunique() == 1]
            here = own.get(type_, at_bus[:0]).set_index("carrier").label
            here = here[~here.index.duplicated()]
            by = pd.concat([here, others.drop(here.index, errors="ignore")])
            given = pd.Series(carrier, c.static.index)
        else:
            by = own.get(type_, at_bus[:0]).label
            given = pd.Series(names, c.static.index)
        found = given.map(by[~by.index.duplicated()].dropna())
        labels = groups.resolved(c, group)
        groups.set_labels(c, group, found.astype(object).where(found.notna(), labels))


def own_labels(n: pypsa.Network, group: str) -> Iterator[tuple[str, pd.DataFrame]]:
    """The carrier and the label of each component, and no label where it has that of
    its bus."""
    for type_ in TYPES:
        c = components(n, type_)
        if c.static.empty:
            continue
        labels = groups.resolved(c, group)
        if type_ != "Bus":
            has_own = group in c.static
            is_own = labels != (groups.inherited(c, group) if has_own else labels)
            labels = labels.where(is_own, None)
        carrier = c.static.get("carrier", pd.Series("", c.static.index)).fillna("")
        table = pd.DataFrame({"carrier": carrier, "label": labels}, dtype=object)
        yield type_, groups.first_scenario(n, table)


def depends(table: pd.DataFrame) -> bool:
    """Whether all with the same carrier have the same label, or all of them none."""
    by = table.label.astype(object).where(table.label.notna(), "\0")
    return bool((by.groupby(table.carrier).nunique() == 1).all())


def nunique(table: pd.DataFrame) -> int:
    return int(table.label[table.label != ""].nunique())
