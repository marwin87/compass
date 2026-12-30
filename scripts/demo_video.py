"""Records the silent, captioned demo video of the portfolio page (1728x1200, H.264) into assets/.

    uv run --with imageio-ffmpeg python scripts/demo_video.py

Same throwaway Docker stack and demo data as the screenshots; AI replies come from the
scripted model. To show another feature, edit film(). Afterwards look at build/demo/sheet.jpg (one
frame every 8 s), then watch the video. A failed run leaves build/demo/fail.png.
"""

import re
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg  # type: ignore[import-not-found, unused-ignore]
import screenshots as s
from playwright.sync_api import Locator, Page, ViewportSize, expect, sync_playwright
from site_stack import PASSWORD, ROOT, stack

SIZE: ViewportSize = {"width": 1728, "height": 1200}
SHEET_DIR = ROOT / "build" / "demo"
OUT = ROOT / "assets" / "compass-demo.mp4"
POSTER = ROOT / "assets" / "demo-poster.png"
NEW_TITLE = "Conference notes: talks to watch"  # must not exist in the demo data

# a recording shows neither the mouse nor any explanation: a fake cursor and a caption bar
OVERLAY = """document.addEventListener('DOMContentLoaded', () => {
  const st = document.createElement('style');
  st.textContent = `
   #cur{position:fixed;z-index:999999;width:18px;height:18px;margin:-9px;border-radius:50%;background:#765bffaa;border:2px solid #fff;box-shadow:0 0 8px #000a;pointer-events:none;left:-50px;top:-50px}
   #cap{position:fixed;z-index:999999;left:50%;bottom:22px;transform:translateX(-50%);background:#fff;color:#16182a;font:600 24px system-ui;padding:13px 28px;border-radius:999px;box-shadow:0 8px 30px #0008;pointer-events:none;white-space:nowrap}
   #cap:empty{display:none}
   #title{position:fixed;inset:0;z-index:999998;display:grid;place-content:center;text-align:center;background:linear-gradient(120deg,#191a38,#262661 55%,#5a47c4);color:#fff;font:600 26px system-ui}
   #title b{display:block;font-size:76px;letter-spacing:-.03em;margin-bottom:12px}`;
  document.head.appendChild(st);
  const cur = document.createElement('div'); cur.id = 'cur';
  const cap = document.createElement('div'); cap.id = 'cap'; cap.textContent = sessionStorage.cap || '';
  document.body.append(cur, cap);
  addEventListener('mousemove', e => { cur.style.left = e.clientX + 'px'; cur.style.top = e.clientY + 'px'; }, true);
});"""


def wait(page: Page, sec: float) -> None:
    page.wait_for_timeout(
        int(sec * 1000)
    )  # pacing for the viewer, not waiting for the app


def caption(page: Page, text: str, sec: float = 1.5) -> None:
    page.evaluate(
        "t => { sessionStorage.cap = t; const c = document.getElementById('cap'); if (c) c.textContent = t; }",
        text,
    )
    wait(page, sec)


def click(page: Page, target: Locator) -> None:
    target.scroll_into_view_if_needed()
    box = target.bounding_box()
    assert box
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=22)
    wait(page, 0.3)
    target.click()
    wait(page, 0.7)


def type_in(page: Page, field: Locator, text: str) -> None:
    click(page, field)
    field.press_sequentially(text, delay=55)
    expect(field).to_have_value(text)
    wait(page, 0.3)


def scroll(page: Page, total: int) -> None:
    for _ in range(30):
        page.mouse.wheel(0, total / 30)
        page.wait_for_timeout(40)


def note(page: Page, title: str) -> Locator:
    return page.locator("#results").get_by_role(
        "button", name=re.compile(re.escape(title))
    )


def film(page: Page) -> None:
    detail = page.locator("#detail")

    page.goto("/login")
    page.evaluate(
        "document.body.insertAdjacentHTML('beforeend', "
        "'<div id=title><div><b>Compass</b>Your notes, ready to answer.</div></div>')"
    )
    wait(page, 0.5)
    page.screenshot(path=POSTER)
    wait(page, 2)
    page.evaluate("document.getElementById('title').remove()")

    caption(page, "A self-hosted knowledge base for one person", 1)
    type_in(page, page.get_by_placeholder("Password"), PASSWORD)
    click(page, page.get_by_role("button", name="Log in"))
    page.wait_for_url(re.compile(r"/$"))

    caption(page, "Notes with categories, tags and Markdown", 1)
    click(page, note(page, "Cheatsheet: Git and Docker"))
    page.mouse.move(900, 500, steps=15)
    scroll(page, 500)
    wait(page, 1.5)
    scroll(page, -500)

    search = page.get_by_placeholder("Search…")
    caption(page, "Search forgives typos: “indxe” finds “index”", 0.5)
    type_in(page, search, "indxe")
    expect(page.locator("#results").get_by_role("button").first).to_contain_text(
        "index"
    )
    click(page, page.locator("#results").get_by_role("button").first)
    wait(page, 1.5)
    caption(page, "Related notes, found by meaning", 0.5)
    expect(detail.get_by_text("Related notes", exact=True)).to_be_visible()
    page.mouse.move(900, 500, steps=15)
    scroll(page, 600)
    wait(page, 2.5)
    scroll(page, -600)
    search.fill("")

    caption(page, "Writing a new note", 0.5)
    click(page, page.get_by_role("button", name="New note"))
    type_in(page, page.get_by_placeholder("Title"), NEW_TITLE)
    body = detail.locator("textarea").first
    type_in(
        page,
        body,
        "## Saturday\n\n- SQLite as a production database\n- Testing with real browsers",
    )
    wait(page, 1)
    click(page, page.get_by_role("button", name="Save", exact=True))
    expect(detail.get_by_role("heading", name=NEW_TITLE)).to_be_visible()
    wait(page, 1.5)

    caption(page, "Ask: answers come only from your notes, with sources", 0.5)
    click(page, page.get_by_role("button", name="Ask", exact=True))
    type_in(
        page,
        page.get_by_placeholder("Ask a question about your notes…"),
        s.CHAT_QUESTION,
    )
    click(page, page.get_by_role("button", name="Send"))
    expect(detail.get_by_text("Sources", exact=True)).to_be_visible()
    wait(page, 4)

    caption(page, "AI summary above a long note", 0.5)
    click(page, note(page, "B-trees from the inside (a long note)"))
    click(page, detail.get_by_role("button", name="Summarize", exact=True))
    expect(detail.get_by_role("heading", name="Key points")).to_be_visible()
    wait(page, 3.5)

    caption(page, "Translation PL ↔ EN, the note stays unchanged", 0.5)
    click(page, note(page, "4-week training plan"))
    click(page, detail.get_by_role("button", name="Translate EN→PL"))
    expect(detail.get_by_role("heading", name="Tydzień 1 i 2")).to_be_visible()
    wait(page, 3)

    caption(page, "Study mode: quiz yourself on your own notes", 0.5)
    click(page, page.get_by_role("link", name="Study mode"))
    expect(page.get_by_text("Mastered: 6 of 12")).to_be_visible()
    wait(page, 2)
    click(
        page,
        page.locator("#studynav").get_by_role("button", name=re.compile("Databases")),
    )
    click(page, page.get_by_role("button", name=re.compile("^Continue")).first)
    expect(page.get_by_role("button", name="Check")).to_be_visible()
    _question, options, right = next(
        (q, o, c)
        for cards in s.STUDY.values()
        for q, o, c, _ in cards
        if page.get_by_text(q).count()
    )
    caption(page, "The server grades the answer and explains it", 2)
    for i in right:
        click(page, page.get_by_label(options[i]))
    click(page, page.get_by_role("button", name="Check"))
    wait(page, 3)

    caption(page, "", 0)
    click(page, page.get_by_role("link", name="Back to notes"))
    click(page, page.get_by_role("link", name="Settings"))
    caption(page, "AI is optional: a cloud model or a local one", 1)
    click(page, page.get_by_role("link", name="AI features"))
    wait(page, 3)
    caption(page, "With a local model your notes stay on your machine", 0.5)
    page.mouse.move(700, 500, steps=15)
    scroll(page, 500)
    wait(page, 2.5)
    scroll(page, 500)
    wait(page, 2)

    caption(page, "", 0)
    click(page, page.get_by_role("link", name="Back to notes"))
    click(page, note(page, "Cheatsheet: Git and Docker"))
    caption(page, "Light and dark theme: press T", 1)
    page.keyboard.press("t")
    wait(page, 3)
    page.keyboard.press("t")
    wait(page, 1.5)
    caption(page, "FastAPI + SQLite, runs with one Docker command", 4)


def main() -> None:
    SHEET_DIR.mkdir(parents=True, exist_ok=True)
    with (
        stack() as url,
        sync_playwright() as p,
        tempfile.TemporaryDirectory() as videos,
    ):
        browser = p.chromium.launch()
        context = browser.new_context(
            base_url=url,
            viewport=SIZE,
            locale="en-US",
            record_video_dir=videos,
            record_video_size=SIZE,
        )
        context.add_init_script(OVERLAY)
        page = context.new_page()
        try:
            film(page)
        except Exception:
            page.screenshot(path=SHEET_DIR / "fail.png")
            raise
        finally:
            context.close()
        browser.close()
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
        source = next(Path(videos).glob("*.webm"))
        run = [ffmpeg, "-y", "-loglevel", "error", "-i"]
        trim = ["-ss", "0.5"]  # the login page shows for a moment before the title card
        h264 = [
            "-c:v",
            "libx264",
            "-crf",
            "23",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
        ]
        subprocess.run([*run, str(source), *trim, *h264, str(OUT)], check=True)
        info = subprocess.run(
            [ffmpeg, "-i", str(OUT)], check=False, capture_output=True, text=True
        ).stderr
        print(
            [x.strip() for x in info.splitlines() if "Duration" in x],
            OUT.stat().st_size // 1024,
            "KB",
        )
        sheet = [
            "-vf",
            "fps=1/8,scale=426:-1,tile=3x5",
            "-frames:v",
            "1",
            "-update",
            "1",
        ]
        subprocess.run(
            [*run, str(OUT), *sheet, str(SHEET_DIR / "sheet.jpg")], check=True
        )


if __name__ == "__main__":
    main()
