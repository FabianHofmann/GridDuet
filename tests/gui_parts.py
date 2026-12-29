"""Find the parts of the page, and wait for them, in the browser tests."""

import asyncio
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from typing import Any

import pypsa
from playwright.sync_api import Page, expect

from gridduet.core.catalogue import CATALOGUE

expect.set_options(timeout=20_000)

MUNICH = {"type": "Bus", "name": "Munich"}
BREMEN = {"type": "Bus", "name": "Bremen", "values": {"x": 8.8, "y": 53.08}}


def schematic(page: Page) -> Any:
    return page.get_by_role("region", name="Schematic")


def map_view(page: Page) -> Any:
    return page.locator("section[aria-label=Map]")


def draw_as(page: Page, name: str) -> None:
    """Draw the network in the open view as a map or as a schematic."""
    if not switch(page, name).is_visible():
        page.get_by_role("tab", name="Overview").click()
    switch(page, name).click()


def switch(page: Page, name: str) -> Any:
    group = page.get_by_role("group", name="Draw the network as")
    return group.get_by_role("button", name=name)


def explorer(page: Page) -> Any:
    return page.get_by_role("navigation", name="Groups and components")


def show_list(page: Page, name: str) -> None:
    """Show the groups or the components in the panel on the left."""
    lists = explorer(page).get_by_role("group", name="Lists")
    button = lists.get_by_role("button", name=name)
    if button.get_attribute("aria-pressed") != "true":
        button.click()


def fold_of(page: Page, type_: str) -> Any:
    """The list of a component type, a composite type or a group on the left."""
    fold = explorer(page).get_by_role("region", name=type_, exact=True)
    if type_ in CATALOGUE:
        show_list(page, "Components")
    elif type_ in {"Energy carrier", "Technology", "Composite type"}:
        show_list(page, "Groups")
    # A group of the user, or a composite type.
    for name in ["Groups", "Components"] * 5:
        if fold.count() > 0:
            break
        show_list(page, name)
        page.wait_for_timeout(200)
    return fold


def listed(page: Page, type_: str, name: str) -> Any:
    """A component in the panel on the left. This opens the list of its type."""
    fold = fold_of(page, type_)
    toggle = fold.locator(".toggle")
    # A list can open by itself at the same time, and the click then closes it again.
    for _ in range(3):
        if toggle.get_attribute("aria-expanded") == "true":
            break
        toggle.click()
        page.wait_for_timeout(200)
    return fold.get_by_role("button", name=name, exact=True)


def title(page: Page) -> Any:
    """What the overview of the inputs or of the results is about."""
    return page.locator(".scope strong")


def scope(page: Page) -> Any:
    """The line below the tabs, which says what each view shows."""
    return page.get_by_role("group", name="What this shows")


def menu_of(page: Page) -> Any:
    """Open the menu of what is selected."""
    page.get_by_role("button", name="More for the selection").click()
    return page.get_by_role("dialog", name="Selection", exact=True)


def new(page: Page, type_: str) -> Any:
    return page.get_by_role("form", name=f"New {type_}", exact=True)


def add(page: Page, type_: str) -> None:
    is_group = type_ == "Carrier"
    show_list(page, "Groups" if is_group else "Components")
    menu = f"Add to the {'groups' if is_group else 'components'}"
    explorer(page).get_by_role("button", name=menu).click()
    explorer(page).locator(".menu-list").get_by_role(
        "button", name=type_, exact=True
    ).click()


def use_tool(server: Any, tool: str, /, **arguments: Any) -> None:
    async def run() -> None:
        async with server.agent() as agent:
            await agent.call_tool(tool, arguments)

    asyncio.run(run())


def eventually(page: Page, read: Callable[[], Any], wanted: Any) -> None:
    """Wait for the server, which saves what is typed after the page shows it."""
    for _ in range(100):
        # What the page tells can be missing at first, such as a view that just opened.
        with suppress(KeyError):
            if read() == wanted:
                return
        page.wait_for_timeout(100)
    assert read() == wanted


def in_thread(function: Any, *args: Any, **kwargs: Any) -> None:
    with ThreadPoolExecutor(1) as pool:
        pool.submit(function, *args, **kwargs).result()


def large_network() -> pypsa.Network:
    n = pypsa.Network(name="Grid of 400")
    buses = [f"bus {i}" for i in range(400)]
    n.add("Bus", buses, x=[i % 20 for i in range(400)], y=[i // 20 for i in range(400)])
    n.add("Line", buses[1:], suffix=" line", bus0=buses[:-1], bus1=buses[1:], x=1)
    for i in range(10):
        n.add("Generator", f"wind {i}", bus="bus 7", p_nom=1)
    n.add("Link", ["up", "down"], bus0=["bus 7", "bus 9"], bus1=["bus 9", "bus 7"])
    return n


def palette(page: Page) -> Any:
    return page.get_by_role("dialog", name="Commands")
