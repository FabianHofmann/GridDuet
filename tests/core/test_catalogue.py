import pypsa
import pytest

from gridduet.core import grid, labels
from gridduet.core.catalogue import CATALOGUE
from gridduet.typescript import TARGET, generate


@pytest.mark.parametrize("type_", CATALOGUE)
def test_the_catalogue_matches_pypsa(type_: str) -> None:
    info = CATALOGUE[type_]
    n = pypsa.Network()
    component = n.c[info.plural]
    assert component.name == type_
    assert set(info.main_attributes) <= set(grid.inputs(n, type_).index)
    assert set(info.result_series) <= set(component.dynamic)


def test_plain_names_tell_attributes_apart() -> None:
    names = {
        type_: list(grid.inputs(pypsa.Network(), type_).index) for type_ in CATALOGUE
    }
    for type_, attributes in names.items():
        found = [label for name in attributes if (label := labels.of(type_, name))]
        assert len(found) == len(set(found)), type_
    known = {name for attributes in names.values() for name in attributes}
    assert set(labels.LABELS) <= known
    assert all(name in names[type_] for type_, name in labels.BY_TYPE)


def test_the_frontend_types_are_current() -> None:
    assert TARGET.read_text() == generate(), "Run: python -m gridduet.typescript"
