"""Read time series from CSV text, one column for each component.

Numbers and times can be written in many ways. If a text can mean two things, it is
refused, because wrong values would be hard to notice later.
"""

import re
import warnings
from io import StringIO
from typing import Literal

import pandas as pd

from pypsa_gui.core.grid import ActionError

TIME_NAMES = {"", "snapshot", "snapshots", "time", "timestamp", "date", "datetime"}
THOUSANDS = re.compile(r"-?[1-9]\d{0,2}(,\d{3})+")

MatchedBy = Literal["time", "order"]


def read(text: str, snapshots: pd.Index) -> tuple[pd.DataFrame, MatchedBy]:
    """The columns of the text, with one row for each snapshot.

    With investment periods, the text has a column for them, or the rows of one.
    """
    if not isinstance(snapshots, pd.MultiIndex):
        return read_rows(text, snapshots)
    steps = {
        str(period): snapshots[snapshots.get_level_values(0) == period].droplevel(0)
        for period in snapshots.unique(0)
    }
    lines = text.removeprefix("\ufeff").strip("\r\n").splitlines()
    given = dict.fromkeys(steps, text)
    if lines and (header := re.match(r'"?period"?[;,\t]', lines[0], re.IGNORECASE)):
        separator = header[0][-1]
        rows = [line.partition(separator) for line in lines[1:]]
        for period in steps:
            own = [rest for year, _, rest in rows if year.strip(' "') == period]
            given[period] = "\n".join([lines[0][header.end() :], *own])
        if len(rows) > sum(map(len, steps.values())):
            raise ActionError("The CSV file has more rows than there are snapshots.")
    found = {}
    matched_by: MatchedBy = "time"
    for period, rest in given.items():
        try:
            found[period], matched_by = read_rows(rest, steps[period])
        except ActionError as error:
            raise ActionError(f"Investment period {period}: {error}") from error
    return pd.concat(found.values()).set_axis(snapshots, axis=0), matched_by


def read_rows(text: str, snapshots: pd.Index) -> tuple[pd.DataFrame, MatchedBy]:
    # A tab at the start belongs to the header of the first column.
    text = text.removeprefix("\ufeff").strip("\r\n")
    if not text.strip():
        raise ActionError("The CSV file is empty.")
    first, _, rest = text.partition("\n")
    separator = max(";\t,", key=first.count)
    decimal = "," if separator != "," and re.search(r"\d,\d", rest) else "."
    cells = [cell.strip().strip('"') for cell in first.split(separator)]
    has_header = not all(is_number(cell, decimal) for cell in cells)
    try:
        table = pd.read_csv(
            StringIO(text),
            sep=separator,
            header=0 if has_header else None,
            dtype=str if decimal == "," else {0: str},
            keep_default_na=False,
            na_values=[""],
            skipinitialspace=True,
        )
    except (ValueError, pd.errors.ParserError) as error:
        raise ActionError(f"This is not a valid CSV file: {error}") from error
    if not isinstance(table.index, pd.RangeIndex):
        raise ActionError("The CSV file has rows that are longer than the first one.")
    if has_header and len(cells) == len(table.columns):
        # Pandas renames columns that occur twice, or have no name.
        table.columns = pd.Index(cells)
    if table.columns.has_duplicates:
        twice = table.columns[table.columns.duplicated()][0]
        raise ActionError(f"The CSV file has two columns with the name '{twice}'.")

    matched_by: MatchedBy = "order"
    labels = table.iloc[:, 0].fillna("").str.strip()
    if (has_header and cells[0].lower() in TIME_NAMES) or are_times(labels, decimal):
        table, matched_by = align(table.iloc[:, 1:], pd.Index(labels), snapshots)
    if len(table) != len(snapshots):
        raise ActionError(
            f"The CSV file has {len(table)} rows, but there are "
            f"{len(snapshots)} snapshots."
        )
    if table.columns.empty:
        raise ActionError("The CSV file has no columns with values.")
    table = table.set_axis(snapshots, axis=0)
    if decimal == ",":
        table = with_points(table)
    return table.apply(numbers), matched_by


def is_number(cell: str, decimal: str = ".") -> bool:
    try:
        float(cell.replace(decimal, "."))
    except ValueError:
        return False
    return True


def are_times(labels: pd.Series, decimal: str) -> bool:
    if any(is_number(cell, decimal) for cell in labels.head(50)):
        return False
    return bool(parse_times(pd.Index(labels)))


def parse_times(labels: pd.Index) -> list[pd.DatetimeIndex]:
    """All readings of the times: 01.06. can be in June or in January."""
    found = []
    for dayfirst in (False, True):
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                times = pd.to_datetime(labels, dayfirst=dayfirst, utc=True)
        except (ValueError, TypeError):
            continue
        found.append(pd.DatetimeIndex(times).tz_localize(None))
    return found


def align(
    table: pd.DataFrame, labels: pd.Index, snapshots: pd.Index
) -> tuple[pd.DataFrame, MatchedBy]:
    """Find the row of each snapshot by its time, or by the time in another year."""
    if not isinstance(snapshots, pd.DatetimeIndex):
        names = snapshots.astype(str)
        if labels.is_unique and names.isin(labels).all():
            return table.set_axis(labels, axis=0).loc[names], "time"
        raise ActionError("The first column does not have the names of the snapshots.")
    readings = parse_times(labels)
    for times in readings:
        if times.is_unique and snapshots.isin(times).all():
            return table.set_axis(times, axis=0).loc[snapshots], "time"
    in_year = "%m-%d %H:%M:%S"
    for times in readings:
        if (
            len(times) == len(snapshots)
            and times.is_monotonic_increasing
            and (times.strftime(in_year) == snapshots.strftime(in_year)).all()
        ):
            return table, "order"
    found = f"from {labels[0]} to {labels[-1]}" if len(labels) else "missing"
    raise ActionError(
        f"The times in the CSV file, {found}, do not match the {len(snapshots)} "
        f"snapshots from {snapshots[0]} to {snapshots[-1]}. Times with a zone are "
        "read as UTC."
    )


def with_points(table: pd.DataFrame) -> pd.DataFrame:
    """Turn decimal commas into points, unless the commas can mean thousands."""
    text = table.stack().astype(str)
    commas = text[text.str.contains(",")]
    if text.str.contains(".", regex=False).any() or (
        len(commas) and commas.str.fullmatch(THOUSANDS).all()
    ):
        raise ActionError(
            "It is not clear if commas and points in the numbers of the CSV file mean "
            "decimals or thousands. Write 1234.5 for example."
        )
    return table.apply(lambda column: column.str.replace(",", "."))


def numbers(column: pd.Series) -> pd.Series:
    values = pd.to_numeric(column, errors="coerce").astype(float)
    if values.isna().any():
        row = int(values.isna().to_numpy().argmax())
        raise ActionError(
            f"Column '{column.name}' has no number for snapshot {column.index[row]}."
        )
    return values
