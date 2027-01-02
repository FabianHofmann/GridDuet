"""Published data: look at it, fill the network, and run it again."""

from typing import Any

import pytest
from playwright.sync_api import Page, expect

from gridduet.core import recipe

pytestmark = pytest.mark.e2e


def open_data(page: Page) -> Any:
    page.get_by_role("tab", name="Data", exact=True).click()
    return page.get_by_role("region", name="Data", exact=True)


def test_fill_a_network(page: Page, server: Any, published: Any) -> None:
    view = open_data(page)
    look = view.get_by_role("button", name="Look at Power plants")
    look.click()
    view.get_by_label("Search").fill("coal")
    expect(view.get_by_role("cell", name="Border coal")).to_be_visible()
    view.get_by_label("Country", exact=True).first.fill("DE")
    expect(view.get_by_role("cell", name="Border coal")).to_have_count(0)
    expect(view.get_by_role("cell", name="Port coal")).to_be_visible()
    look.click()

    plants = view.get_by_role("form", name="Power plants")
    plants.get_by_label("Country").fill("DE")
    plants.get_by_role("button", name="Add the power plants").click()
    outcome = view.get_by_role("status")
    expect(outcome).to_contain_text("Left out 50 MW of hydro")
    # The form suggests the profiles of the network.
    expect(outcome).to_contain_text("onwind 300 MW")
    assert "Hamburg coal" in server.session.network.generators.index

    costs = view.get_by_role("form", name="Costs")
    gas = costs.locator("label").filter(has=page.get_by_text("gas", exact=True))
    gas.locator("select").select_option("CCGT")
    costs.get_by_role("button", name="Set the costs").click()
    expect(outcome).to_contain_text("euros of 2025")
    generators = server.session.network.generators
    assert generators.marginal_cost["Munich gas"] == 4 + 30 / 0.5

    demand = view.get_by_role("form", name="Demand")
    # It is about the same country as the other part.
    expect(demand.get_by_label("Country")).to_have_value("DE")
    demand.get_by_role("button", name="Add the demand").click()
    expect(outcome).to_contain_text("Changed 6")

    # The form knows the recipe, and another year replaces the plants.
    plants.get_by_label("Year").fill("2020")
    plants.get_by_role("button", name="Run it again").click()
    expect(outcome).to_contain_text("Removed")
    assert "Hamburg nuclear" in server.session.network.generators.index
    saved = recipe.read(server.session.network)
    assert saved["power_plants"]["options"]["year"] == 2020
    assert set(saved) == {"demand", "power_plants", "costs"}

    plants.get_by_role("button", name="Remove").click()
    expect(plants.get_by_role("button", name="Add the power plants")).to_be_visible()
    assert "Hamburg coal" not in server.session.network.generators.index


def test_delete_a_download(page: Page, published: Any) -> None:
    view = open_data(page)
    view.get_by_role("button", name="Delete the download of Power plants").click()
    expect(view.get_by_role("button", name="Download Power plants")).to_be_visible()
