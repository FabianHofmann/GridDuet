import pypsa
import pytest

from gridduet.core import grid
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


def test_the_frontend_types_are_current() -> None:
    assert TARGET.read_text() == generate(), "Run: python -m gridduet.typescript"
