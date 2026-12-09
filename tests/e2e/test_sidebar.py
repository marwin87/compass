"""The sidebar folds to a strip of icons on the desktop and opens categories and tags beside their icon."""

import re

import httpx2 as httpx
from playwright.sync_api import Page, expect

from tests.e2e.pages import T, card, seed, unique


def side_width(page: Page) -> float:
    box = page.locator("#side").bounding_box()
    assert box is not None
    return box["width"]


def test_the_sidebar_folds_to_icons_and_the_choice_is_kept(app: Page) -> None:
    app.locator("#sidetoggle").click()
    expect(app.locator("html")).to_have_attribute("data-side", "slim")
    expect(app.locator("#sidetoggle")).to_have_attribute("aria-label", T["side_expand"])
    assert side_width(app) < 80  # reduced motion: no animation to wait for
    # the logo and the logout stay; the navigation is still there, as icons
    expect(app.locator("#side .logo .dot")).to_be_visible()
    expect(app.locator("#side").get_by_role("button", name=T["logout"])).to_be_visible()
    expect(
        app.locator("#side").get_by_role("button", name=T["trash_h"])
    ).to_be_visible()
    expect(app.locator("#side .tagline")).to_be_hidden()
    app.reload()  # kept on the server: no flash, still folded
    expect(app.locator("html")).to_have_attribute("data-side", "slim")
    app.locator("#sidetoggle").click()
    expect(app.locator("html")).not_to_have_attribute("data-side", "slim")
    expect(app.locator("#side .tagline")).to_be_visible()


def test_a_folded_category_icon_opens_the_list_beside_it(
    app: Page, api: httpx.Client
) -> None:
    name, title = unique("Kat"), unique("Notatka")
    cat = api.post("/api/categories", json={"name": name}).json()["id"]
    seed(api, {"title": title, "body": "tresc", "category_id": cat})
    api.put("/api/settings", json={"side_collapsed": True})
    app.reload()
    expect(app.locator("#grp-cat")).to_be_hidden()
    app.locator("#catrb").click()
    expect(app.locator("#grp-cat")).to_be_visible()
    app.locator("#grp-cat").get_by_role("button", name=re.compile(name)).click()
    expect(app.locator("#grp-cat")).to_be_hidden()  # a pick closes the panel
    expect(card(app, title)).to_be_visible()
    expect(app.locator("#catrb")).to_have_class(
        re.compile(r"\bactive\b")
    )  # the filter shows on the icon


def test_the_bracket_key_and_escape(app: Page) -> None:
    app.evaluate(
        "document.activeElement.blur()"
    )  # the search box has the focus on load
    app.keyboard.press("[")
    expect(app.locator("html")).to_have_attribute("data-side", "slim")
    app.locator("#tagrb").click()
    expect(app.locator("#grp-tag")).to_be_visible()
    app.keyboard.press("Escape")
    expect(app.locator("#grp-tag")).to_be_hidden()
    app.keyboard.press("[")
    expect(app.locator("html")).not_to_have_attribute("data-side", "slim")


def test_the_same_logo_folds_the_sidebar_on_every_page(app: Page) -> None:
    for path in ("/", "/study", "/settings"):
        app.goto(path)
        side = app.locator("#side, .snav")
        expect(app.locator("#sidetoggle")).to_have_count(1)
        before = side.bounding_box()
        assert before is not None and before["width"] > 200
        app.locator("#sidetoggle").click()
        expect(app.locator("html")).to_have_attribute("data-side", "slim")
        after = side.bounding_box()
        assert after is not None and after["width"] < 80
        # the logo and the way out stay, and the choice follows to the next page
        expect(app.locator("#sidetoggle .dot")).to_be_visible()
        expect(side.get_by_role("button", name=T["logout"])).to_be_visible()
        app.locator("#sidetoggle").click()
        expect(app.locator("html")).not_to_have_attribute("data-side", "slim")
    app.goto("/")
    app.locator("#sidetoggle").click()
    app.goto("/settings")
    expect(app.locator("html")).to_have_attribute("data-side", "slim")
