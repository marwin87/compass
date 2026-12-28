"""Screenshots for the portfolio page: `uv run python scripts/site_screenshots.py` (writes assets/*.png).

The app runs in Docker (scripts/site_stack.py). SHOTS_OUT=dir writes elsewhere.
"""

import os
import re
from pathlib import Path

import screenshots as s
from playwright.sync_api import Page, ViewportSize, expect, sync_playwright
from site_stack import PASSWORD, ROOT, stack

OUT_DIR = Path(os.environ.get("SHOTS_OUT", ROOT / "assets"))


VIEWPORT: ViewportSize = {"width": 1280, "height": 1240}


def shot(page: Page, name: str, part: str, height: int = 0) -> None:
    """Saves one part of the screen (never the whole window: the page it lands on already looks like
    the app) in both themes: the app's colors hang on one attribute. `height` cuts a tall part."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    box = page.locator(part).bounding_box()
    assert box
    if height:
        box["height"] = min(box["height"], height)
    for theme in ("light", "dark"):
        page.evaluate("t => document.documentElement.dataset.theme = t", theme)
        page.screenshot(
            path=OUT_DIR / f"{name}-{theme}.png", clip=box, animations="disabled"
        )
    print("saved", name)


def steps(page: Page) -> None:
    detail = page.locator("#detail")
    page.goto("/login")
    page.get_by_placeholder("Password").fill(PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(re.compile(r"/$"))

    page.get_by_role("button", name="Ask", exact=True).click()
    page.get_by_placeholder("Ask a question about your notes…").fill(s.CHAT_QUESTION)
    page.get_by_role("button", name="Send").click()
    expect(detail.get_by_text("Sources", exact=True)).to_be_visible()
    shot(page, "chat", ".chatcard", height=336)

    page.set_viewport_size(
        {"width": 560, "height": 900}
    )  # phone layout: just the search and its results
    page.goto("/")
    with page.expect_response(lambda r: "q=indkes" in r.url):
        page.get_by_placeholder("Search…").fill("indkes")
    expect(page.locator("#results").get_by_role("button")).to_have_count(3)
    shot(page, "search", ".app > main", height=520)
    page.set_viewport_size(VIEWPORT)

    page.goto("/")
    s.open_note(page, "B-drzewo od środka (długa notatka)")
    detail.get_by_role("button", name="Summarize", exact=True).click()
    expect(detail.get_by_role("heading", name="Najważniejsze punkty")).to_be_visible()
    shot(page, "summary", "#detail .aisum:not(.related)")

    page.get_by_role("link", name="Study mode").click()
    expect(page.get_by_role("heading", name="Study mode", level=1)).to_be_visible()
    expect(page.get_by_text("Mastered: 6 of 12")).to_be_visible()
    shot(page, "study", "#stview", height=640)

    page.goto("/settings#ai")
    expect(page.locator("#ai-status")).not_to_be_empty()
    page.locator("#ai").scroll_into_view_if_needed()
    shot(page, "settings-ai", "#ai .aiframe")


def main() -> None:
    with stack() as url, sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            base_url=url,
            viewport=VIEWPORT,
            locale="en-US",
            reduced_motion="reduce",
        )
        steps(context.new_page())
        browser.close()


if __name__ == "__main__":
    main()
