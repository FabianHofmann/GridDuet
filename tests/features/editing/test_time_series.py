from typing import Any

import pandas as pd
import pytest

from pypsa_gui.core.grid import ActionError
from pypsa_gui.core.session import Session

HOURS = pd.date_range("2030-06-01", periods=24, freq="h")
NAMES = ["Berlin load", "Munich load"]


@pytest.fixture
def table(session: Session) -> pd.DataFrame:
    assert list(session.network.snapshots) == list(HOURS)
    values = {name: [i * 10.5 + k for i in range(24)] for k, name in enumerate(NAMES)}
    return pd.DataFrame(values, index=HOURS)


def imported(session: Session) -> list[float]:
    values = session.network.loads_t.p_set[NAMES]
    return [float(v) for v in values.to_numpy().ravel()]


@pytest.mark.parametrize(
    "to_text",
    [
        lambda t: t.to_csv(),
        lambda t: t.to_csv(index_label="snapshot"),
        lambda t: t.to_csv(sep=";", decimal=","),
        lambda t: t.to_csv(sep="\t", index=False),
        lambda t: "\ufeff" + t.sample(frac=1, random_state=1).to_csv(),
        lambda t: pd.concat([t.shift(24, freq="h"), t]).to_csv(),
        lambda t: t.tz_localize("UTC").to_csv(),
        lambda t: t.set_axis(t.index - pd.DateOffset(years=10)).to_csv(),
        lambda t: t.to_csv(sep="\t"),
        lambda t: t.to_csv(date_format="%d.%m.%Y %H:%M", sep=";", decimal=","),
    ],
    ids=[
        "plain",
        "pypsa",
        "german",
        "tabs",
        "shuffled",
        "longer",
        "zone",
        "year",
        "copied",
        "dayfirst",
    ],
)
def test_csv_files_of_many_kinds(
    call: Any, session: Session, table: pd.DataFrame, to_text: Any
) -> None:
    text = to_text(table.assign(Atlantis=1.0))
    found = call("import_time_series", type="Load", attribute="p_set", csv=text)
    assert found["imported"] == NAMES
    assert found["ignored"] == ["Atlantis"]
    assert imported(session) == [float(v) for v in table.to_numpy().ravel()]
    call("undo")
    assert imported(session) != [float(v) for v in table.to_numpy().ravel()]


def test_a_file_from_the_workspace(
    call: Any, session: Session, table: pd.DataFrame
) -> None:
    table.to_csv(session.workspace / "loads.csv")
    call("import_time_series", type="Load", attribute="p_set", path="loads.csv")
    assert imported(session) == [float(v) for v in table.to_numpy().ravel()]
    with pytest.raises(ActionError, match="workspace"):
        call("import_time_series", type="Load", attribute="p_set", path="../x.csv")


def test_one_column_for_a_chosen_component(call: Any, session: Session) -> None:
    text = "\n".join(str(i / 24) for i in range(24))
    arguments = {"type": "Generator", "attribute": "p_max_pu", "csv": text}
    call("import_time_series", **arguments, names=["Munich gas"])
    values = session.network.generators_t.p_max_pu["Munich gas"]
    assert values.tolist() == [i / 24 for i in range(24)]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "empty"),
        ("Berlin load\n1\n2\n", "2 rows"),
        ("time,Berlin load\n2030-01-01,1\n", "do not match"),
        ("Atlantis\n" + "1\n" * 24, "No column"),
        ("Berlin load,Berlin load\n" + "1,2\n" * 24, "two columns"),
        ("Berlin load\n" + "1\n" * 23 + "x\n", "no number"),
        ("Berlin load,Munich load\n-,2\n" + "1,2\n" * 23, "no number"),
        ("Berlin load,Munich load\n" + "1,2,3\n" * 24, "longer"),
        ("Berlin load\tMunich load\n" + "1,234\t5\n" * 24, "thousands"),
        ("Berlin load;Munich load\n" + "1.234;980,5\n" * 24, "thousands"),
    ],
)
def test_unusable_files_say_why(call: Any, text: str, message: str) -> None:
    with pytest.raises(ActionError, match=message):
        call("import_time_series", type="Load", attribute="p_set", csv=text)


def test_only_some_attributes_vary(call: Any) -> None:
    text = "Berlin load\n" + "1\n" * 24
    with pytest.raises(ActionError, match="time series"):
        call("import_time_series", type="Load", attribute="sign", csv=text)


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.shift(1, freq="h"),
        lambda t: t.shift(30, freq="D"),
        lambda t: t.set_axis(t.index - pd.DateOffset(years=10)).iloc[::-1],
        lambda t: t.tz_localize("Europe/Berlin"),
    ],
    ids=["hour", "month", "reversed", "zone"],
)
def test_other_times_are_refused_not_guessed(
    call: Any, session: Session, table: pd.DataFrame, change: Any
) -> None:
    before = imported(session)
    with pytest.raises(ActionError, match="do not match"):
        text = change(table).to_csv()
        call("import_time_series", type="Load", attribute="p_set", csv=text)
    assert imported(session) == before
