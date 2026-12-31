"""Group networks by the groups of the shown one, if they have none of that name.

So one group is enough to compare many networks, and none of the others is changed.
"""

import copy
import weakref

import pandas as pd

from gridduet.core import groups
from gridduet.features.results.facts import Rows

TECHNOLOGY = ["type", "carrier", "bus_carrier"]


def lend(home: Rows, known: Rows) -> Rows:
    """The statistics of another network, with the groups that it lacks."""
    if known.lent and known.lent[0]() is home:
        return known.lent[1]
    has = {*known.regions, *known.labels}
    wanted = [group for group in (*home.regions, *home.labels) if group not in has]
    found = {group: labels_in(home, known, group) for group in wanted}
    found = {group: labels for group, labels in found.items() if (labels != "").any()}
    if not found:
        return known
    view = copy.copy(known)
    # The statistics of before do not depend on the groups, and take long.
    before = known.lent[1].__dict__ if known.lent else {}
    view.__dict__.update({k: v for k, v in before.items() if k not in known.__dict__})
    view.__dict__.pop("limits", None)
    rows = known.rows.assign(**found)
    buses = rows[rows.type == "Bus"].drop_duplicates("name").set_index("name")
    places = [group for group in found if group in home.regions]
    view.rows = rows
    view.regions = known.regions | {group: buses[group] for group in places}
    view.labels = [*known.labels, *(group for group in found if group not in places)]
    view.borrowed = tuple(found)
    view.lent = None
    known.lent = (weakref.ref(home), view)
    return view


def labels_in(home: Rows, known: Rows, group: str) -> pd.Series:
    """What each row of the other network would be labelled as in the shown one."""
    rows, labels = known.rows, home.rows[group]
    if is_by_technology(home, group):
        # New names do not matter, such as those of plants at other places.
        for keys in (TECHNOLOGY, ["carrier"]):
            by = labels.groupby([home.rows[key] for key in keys])
            if keys == TECHNOLOGY:
                index = pd.MultiIndex.from_frame(rows[keys])
                found = pd.Series(by.first().reindex(index).to_numpy(), rows.index)
            else:
                # Such as a battery that is another type of component there.
                alone = by.first()[by.nunique() == 1].drop("", errors="ignore")
                found = found.fillna(rows.carrier.map(alone))
        return found.astype(object).fillna("")
    found = labels[~labels.index.duplicated()].reindex(rows.index)
    if group in home.regions:
        found = found.fillna(rows.bus.map(home.regions[group]))
    return found.astype(object).fillna("")


def is_by_technology(home: Rows, group: str) -> bool:
    """Whether all of a technology has the same label. For a place, it is a chance."""
    if group not in groups.custom(home.n):
        return False
    labels = home.rows[group]
    if group in home.regions and labels[labels != ""].nunique() < 2:
        return False
    by = labels.groupby([home.rows[key] for key in TECHNOLOGY])
    return bool((by.nunique() == 1).all())
