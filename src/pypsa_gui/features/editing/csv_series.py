"""Read time series from CSV text, one column for each component."""

import re
from io import StringIO

import pandas as pd

from pypsa_gui.core.grid import ActionError

TIME_NAMES = {"", "snapshot", "snapshots", "time", "timestamp", "date", "datetime"}


def read(text: str, snapshots: pd.Index) -> pd.DataFrame:
    """The columns of the text, with one row for each snapshot."""
    text = text.removeprefix("\ufeff").strip()
    if not text:
        raise ActionError("The CSV file is empty.")
    first, _, rest = text.partition("\n")
    separator = max(";\t,", key=first.count) if re.search(r"[;\t,]", first) else ","
    uses_comma = separator != "," and re.search(r"\d,\d", rest) is not None
    decimal = "," if uses_comma else "."
    cells = [cell.strip().strip('"') for cell in first.split(separator)]
    has_header = not all(is_number(cell, decimal) for cell in cells)
    try:
        table = pd.read_csv(
            StringIO(text),
            sep=separator,
            decimal=decimal,
            header=0 if has_header else None,
            # Names like "1" or "NA" stay as they are, also if one occurs twice.
            dtype={0: str},
            skipinitialspace=True,
        )
    except (ValueError, pd.errors.ParserError) as error:
        raise ActionError(f"This is not a valid CSV file: {error}") from error
    if has_header and len(cells) == len(table.columns):
        table.columns = pd.Index(cells)
    if table.columns.has_duplicates:
        twice = table.columns[table.columns.duplicated()][0]
        raise ActionError(f"The CSV file has two columns with the name '{twice}'.")

    times = table.iloc[:, 0]
    is_time = has_header and cells[0].lower() in TIME_NAMES
    is_text = not all(is_number(str(cell), decimal) for cell in times.head(50))
    if is_time or (is_text and len(table.columns) > 1):
        table = align(table.iloc[:, 1:].set_axis(times, axis=0), snapshots)
    elif len(table) != len(snapshots):
        raise ActionError(
            f"The CSV file has {len(table)} rows, but there are "
            f"{len(snapshots)} snapshots."
        )
    if table.columns.empty:
        raise ActionError("The CSV file has no columns with values.")
    return table.set_axis(snapshots, axis=0).apply(numbers, decimal=decimal)


def is_number(cell: str, decimal: str) -> bool:
    try:
        float(cell.replace(decimal, "."))
    except ValueError:
        return False
    return True


def align(table: pd.DataFrame, snapshots: pd.Index) -> pd.DataFrame:
    """Find the row of each snapshot by its time. Take the order if the times differ."""
    if isinstance(snapshots, pd.DatetimeIndex):
        try:
            times = pd.DatetimeIndex(pd.to_datetime(table.index)).tz_localize(None)
        except (ValueError, TypeError):
            times = pd.DatetimeIndex([])
        if times.is_unique and snapshots.isin(times).all():
            return table.set_axis(times, axis=0).loc[snapshots]
    elif table.index.is_unique and snapshots.astype(str).isin(table.index).all():
        return table.loc[snapshots.astype(str)]
    if len(table) == len(snapshots):
        return table
    raise ActionError(
        f"The CSV file has {len(table)} rows that do not match the {len(snapshots)} "
        f"snapshots from {snapshots[0]} to {snapshots[-1]}."
    )


def numbers(column: pd.Series, decimal: str) -> pd.Series:
    if column.dtype == object or isinstance(column.dtype, pd.StringDtype):
        column = column.str.replace(decimal, ".")
    values = pd.to_numeric(column, errors="coerce").astype(float)
    if values.isna().any():
        row = int(values.isna().to_numpy().argmax())
        raise ActionError(
            f"Column '{column.name}' has no number for snapshot {column.index[row]}."
        )
    return values
