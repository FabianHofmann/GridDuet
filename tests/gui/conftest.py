"""The page of the app in a browser."""

import os
from collections.abc import Iterator
from typing import Any

import pytest
from gui_parts import draw_as, schematic
from playwright.sync_api import Page, expect, sync_playwright

from gridduet.transport.server import FRONTEND


@pytest.fixture
def page(server: Any) -> Iterator[Page]:
    assert FRONTEND.is_dir(), "Build it first: npm --prefix frontend run build"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            executable_path=os.environ.get("CHROMIUM_PATH")
        )
        page = browser.new_page(viewport={"width": 1500, "height": 950})
        problems: list[str] = []
        page.on("pageerror", lambda error: problems.append(str(error)))
        page.goto(f"{server.url}/#token={server.access.human_token}")
        # The app starts with the map. The schematic has elements that tests can find.
        draw_as(page, "Schematic")
        expect(schematic(page).get_by_text("Berlin", exact=True)).to_be_visible()
        yield page
        browser.close()
        assert not problems
