"""Regenerates README screenshots: `uv run python scripts/screenshots.py` (writes OUT_DIR/*.png).

=== INSTRUCTIONS FOR CLAUDE: reusing this file in another app ===========================================
This file is self-contained and has no dependency on the app it lives in. To use it elsewhere:
 1. Copy it to <app>/scripts/screenshots.py. Do not change the part marked "GENERIC RUNNER" (bottom).
 2. Read the app first: how it starts, its health/ready URL, how it logs in, what demo data exists,
    which pages are worth showing, and the visible texts/roles of the controls (README, pyproject,
    package.json, the code of the UI). Never guess selectors.
 3. Edit ONLY the three marked sections:
      A. CONFIG   - start command, env, health URL, output dir, viewport, locale, theme.
      B. seed()   - put the app in a good-looking state through its API or CLI (demo data, settings).
                    Return nothing; raise (assert) when something fails. Delete the body if not needed.
      C. steps()  - the screenshots: navigate/click/fill, wait for a visible result, call shot(page, name).
 4. Dependencies: playwright (+ `playwright install chromium` once) and httpx. Add them as dev deps
    (Python: `uv add --dev playwright httpx`). A non-Python app is fine: START_CMD is any command.
 5. Use a TEMPORARY database/data dir in ENV so the real data is never touched.
 6. Selectors: get_by_role / get_by_label / get_by_placeholder / get_by_text first, get_by_test_id only
    if those are ambiguous; never CSS/XPath. Never wait_for_timeout: wait for state with expect(...)
    .to_be_visible(), page.wait_for_url(), page.expect_response(...).
 7. Run it, then LOOK at every PNG (Read tool): no cut-off content, no error toasts, no empty states,
    no real personal data, the interesting part is visible. Fix and re-run until they are right.
 8. Add the images to README.md with a one-line caption each, and a line on how to regenerate them.
 9. Third-party calls (an LLM, payments, mail) must not need real keys: if the app talks to such a
    service, point it at a small local stub (see FakeModel below, an example of an OpenAI-compatible
    one) and say so in a comment. Remove the stub when the app has nothing like it.
Compass-specific bits in this copy (examples to replace): COMPASS_* env, /api/import, the AI stub,
the note titles and the button names in steps().
=========================================================================================================
"""

import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Literal

import httpx2 as httpx
from playwright.sync_api import Page, ViewportSize, expect, sync_playwright

ROOT = Path(__file__).resolve().parent.parent

# ===== A. CONFIG (edit) ==================================================================================
OUT_DIR = ROOT / "assets"
# tall enough for the whole side panel (logo to Log out) without scrolling
VIEWPORT: ViewportSize = {"width": 1280, "height": 1240}
LOCALE = "en-US"  # the browser language; many apps pick their UI language from it
COLOR_SCHEME: Literal["dark", "light"] = (
    "dark"  # "dark" | "light"; for apps that follow the OS theme
)
PASSWORD = "screenshots"  # the login used below (steps/seed), set through ENV when the app needs one
HEALTH_PATH = "/health"  # a URL that answers 200 when the app is up ("/" if there is no health route)
START_CMD = [  # {port} is replaced with a free port. Any command works (npm run dev -- --port {port}...)
    sys.executable,
    "-m",
    "uvicorn",
    "compass.main:app",
    "--port",
    "{port}",
    "--log-level",
    "warning",
]


def env(data_dir: str) -> dict[str, str]:
    """Environment for the app: secrets and a TEMPORARY data location (`data_dir` is a fresh temp folder)."""
    return {
        **os.environ,
        "COMPASS_PASSWORD": PASSWORD,
        "COMPASS_SECRET_KEY": "screenshots-secret-key-0123456789abcdef",
        "COMPASS_DB_PATH": f"{data_dir}/compass.db",
    }


# ===== (optional) stub of an external service the app calls; here an OpenAI-compatible model ==========
SUMMARY = (
    "## Summary\n\nA B-tree is a shallow, balanced structure that lets a database find rows without "
    "scanning the whole table. An index makes reads faster at the price of writes and space, and "
    "`EXPLAIN` shows whether a query uses it.\n\n## Key points\n\n"
    "- Even a billion rows is usually 3 to 4 levels of the tree.\n"
    "- A full node splits in two and the middle key moves up.\n"
    "- In a composite index the order of the columns matters.\n"
    "- A function on a column in `WHERE` disables a plain index.\n"
)
TRANSLATION = (
    "## Tydzień 1 i 2\n\n- Pon: góra ciała\n- Śr: dół ciała\n- Pt: cardio, 30 min\n\n"
    "## Tydzień 3 i 4\n\nTo samo, plus jedna seria w każdym ćwiczeniu i 60 minut spaceru w niedzielę.\n\n"
    "> [!NOTE]\n> Najważniejsze jest nie opuścić więcej niż 2 dni z rzędu.\n"
)
# the file the "Load Data" shot sends, and the notes the stub "writes" from it
IMPORT_FILE = (
    "Team notes. Deploy on Tuesdays after 10. Rotate the API keys every 90 days."
)
IMPORTED = [
    {
        "title": "Deployment day",
        "body": "## When\n\nDeploy on **Tuesdays after 10**.",
        "category": "Programming",
        "tags": ["devops", "tips"],
    },
    {
        "title": "API key rotation",
        "body": "Rotate the API keys **every 90 days**.",
        "category": "Programming",
        "tags": ["security", "api"],
    },
]


# Study mode: the questions the stub "writes" for a note (by its title); (question, options, right indexes, why)
STUDY = {
    "B-trees from the inside (a long note)": [
        (
            "How many levels does a B-tree usually have, even with a billion rows?",
            ["3 to 4", "about 100", "as many as rows", "exactly 10"],
            [0],
            "The tree is shallow, so a search takes only a few steps.",
        ),
        (
            "What happens to a B-tree node that overflows?",
            [
                "It splits in two and the middle key moves up",
                "It is deleted",
                "The whole table is rebuilt",
            ],
            [0],
            "Splitting keeps the tree balanced.",
        ),
    ],
    "Database index": [
        (
            "Which index type supports only equality comparisons?",
            ["B-tree", "Hash", "Composite index"],
            [1],
            "A hash keeps no order, so it cannot serve ranges.",
        ),
        (
            "What do extra indexes cost?",
            ["Slower reads", "Slower INSERT and UPDATE, and more space", "Lost data"],
            [1],
            "Every index must be updated on a write.",
        ),
    ],
    "SQL joins in a nutshell": [
        (
            "Which JOIN returns all rows from the left table, with NULL where the right has no match?",
            ["INNER JOIN", "LEFT JOIN", "FULL OUTER JOIN", "CROSS JOIN"],
            [1],
            "LEFT JOIN does not lose rows from the left side.",
        ),
        (
            "Which JOIN returns only the matching rows of both tables?",
            ["INNER JOIN", "LEFT JOIN", "FULL OUTER JOIN"],
            [0],
            "INNER JOIN drops rows without a partner.",
        ),
    ],
    "Transactions and ACID": [
        (
            "What does the A in ACID stand for?",
            ["Atomicity: all or nothing", "Availability", "Authorization"],
            [0],
            "A transaction happens as a whole or not at all.",
        ),
        (
            "Which isolation levels does the note list?",
            ["READ COMMITTED", "REPEATABLE READ", "SERIALIZABLE", "READ NOTHING"],
            [0, 1, 2],
            "The first three are standard isolation levels.",
        ),
    ],
    "Normalization (1NF to 3NF)": [
        (
            "What does the first normal form require?",
            [
                "Atomic values",
                "No transitive dependencies",
                "No dependency on part of a key",
            ],
            [0],
            "1NF: atomic values.",
        ),
        (
            "Is denormalization ever justified?",
            ["Never", "Yes, as a deliberate choice for speed"],
            [1],
            "Redundancy buys faster reads.",
        ),
    ],
    "Quick SQL notes": [
        (
            "What does EXPLAIN show?",
            ["The query plan", "The history of a table", "The size of the database"],
            [0],
            "The plan says whether an index is used.",
        ),
        (
            "Does LIMIT without ORDER BY give predictable rows?",
            ["Yes", "No, the rows are arbitrary"],
            [1],
            "Without ORDER BY the order is not guaranteed.",
        ),
    ],
    "Binary search": [
        (
            "What is the complexity of binary search?",
            ["O(n)", "O(log n)", "O(n^2)"],
            [1],
            "The range halves at every step.",
        ),
        (
            "What does binary search require?",
            ["A sorted array", "A hash table", "Unique text keys"],
            [0],
            "Without order you cannot pick a half.",
        ),
    ],
    "Big O complexity": [
        (
            "What is the complexity of a loop inside a loop?",
            ["O(n)", "O(n log n)", "O(n^2)"],
            [2],
            "Two nested loops over n items.",
        ),
        (
            "Which case does Big O usually describe?",
            ["Best", "Worst", "Random"],
            [1],
            "It describes growth in the worst case.",
        ),
    ],
}
STUDY_SHOWN = "Which JOIN returns all rows from the left table, with NULL where the right has no match?"
STUDY_HINT = (
    "Think about what happens to the rows of the left table that have no partner on the right. "
    "Your note lists three joins and says what each one keeps: which of them keeps every row of the left table?"
)
STUDY_WHY = (
    "LEFT JOIN keeps every row of the left table and fills the columns of the right one with NULL where "
    "there is no match. INNER JOIN would drop those rows, and FULL OUTER JOIN would also keep the "
    "unmatched rows of the right table."
)


def study_cards(title: str) -> str:
    """The questions for a note; a note without hand-written ones gets one plain question (those
    categories only show their counts)."""
    cards = STUDY.get(title) or [
        (
            f"What is the note “{title}” about?",
            [title, "A cooking recipe", "A travel plan"],
            [0],
            "The title of the note says what it is about.",
        )
    ]
    return json.dumps(
        [
            {"question": q, "options": o, "correct": c, "explanation": why}
            for q, o, c, why in cards
        ]
    )


CHAT_QUESTION = "Why does a function in WHERE disable an index?"
CHAT_ANSWER = (
    "A function on a column in `WHERE` disables a plain index, so the database reads the whole table "
    "instead of walking the tree{b}. Leave the column bare, or index the expression itself{i}."
)


def embedding(text: str) -> list[float]:
    """A stand-in for an embedding model: words and their 5-letter stems hashed into 128 buckets (same words,
    and Polish inflections of them, give close vectors)."""
    vector = [0.0] * 128
    for word in re.findall(r"\w+", text.lower()):
        if len(word) >= 3:
            vector[zlib.crc32(word.encode()) % 128] += 1.0
        if len(word) >= 6:
            vector[zlib.crc32(word[:5].encode()) % 128] += 1.0
    return vector


class FakeModel(BaseHTTPRequestHandler):
    def _send(self, body: bytes, kind: str = "application/json") -> None:
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _reply(self, text: str) -> None:
        self._send(json.dumps({"choices": [{"message": {"content": text}}]}).encode())

    def do_POST(self) -> None:
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path.endswith("/embeddings"):
            rows = [
                {"index": i, "embedding": embedding(text)}
                for i, text in enumerate(payload["input"])
            ]
            return self._send(json.dumps({"data": rows}).encode())
        messages = payload["messages"]
        system = messages[0]["content"]
        if system.startswith(
            "Write multiple-choice"
        ):  # study mode: questions for one note
            title = messages[-1]["content"].split("\n", 1)[0].removeprefix("# ")
            return self._reply(study_cards(title))
        if system.startswith(
            "You help a student"
        ):  # study mode: a hint, or a talk after checking
            return self._reply(
                STUDY_HINT if "not answered it yet" in system else STUDY_WHY
            )
        if system.startswith(
            "You are a friendly assistant"
        ):  # the chat: cite the excerpts it was given
            prompt = messages[-1]["content"]
            numbers = {  # note title -> number of its excerpt
                m[2]: m[1]
                for m in re.finditer(
                    r"^\[(\d+)\] (?:\(#\d+\) )?(.+)$", prompt, re.MULTILINE
                )
            }

            def cite(title: str) -> str:
                return f" [{numbers[title]}]" if title in numbers else ""

            answer = CHAT_ANSWER.format(
                b=cite("B-trees from the inside (a long note)"),
                i=cite("Database index"),
            )
            events = [
                {"choices": [{"delta": {"content": word + " "}}]}
                for word in answer.split()
            ]
            body = (
                "".join(f"data: {json.dumps(e)}\n\n" for e in events)
                + "data: [DONE]\n\n"
            )
            return self._send(body.encode(), "text/event-stream")
        if system.startswith("You turn a part"):  # Load Data: notes from a file
            event = {"choices": [{"delta": {"content": json.dumps(IMPORTED)}}]}
            body = f"data: {json.dumps(event)}\n\ndata: [DONE]\n\n"
            return self._send(body.encode(), "text/event-stream")
        if system.startswith("You receive a SOURCE"):  # Load Data: nothing missing
            return self._reply("[]")
        text = SUMMARY if system.startswith("Summarize") else TRANSLATION
        self._send(json.dumps({"choices": [{"message": {"content": text}}]}).encode())

    def log_message(self, *args: object) -> None:
        pass


# Saved conversations for the "manage conversations" shot: (title, days since the last message, questions asked)
OLD_CHATS = [
    ("Training plan: what about recovery?", 2, 3),
    ("Indexes in SQLite", 6, 2),
    ("Git cheatsheet: undoing changes", 15, 4),
    ("A recipe for focaccia", 41, 2),
    ("Home budget for 2026", 58, 5),
    ("Notes from the team meeting", 95, 3),
    ("Trip to Lisbon: day by day", 140, 6),
]


def conversations() -> list[dict[str, object]]:
    """Chats in the export format, dated relative to today so the 30-day mark is always visible."""
    now = datetime.now(UTC)
    out: list[dict[str, object]] = []
    for title, days, turns in OLD_CHATS:
        last = now - timedelta(days=days)
        messages: list[dict[str, object]] = []
        for n in range(turns * 2):
            at = (last - timedelta(minutes=(turns * 2 - n) * 2)).isoformat(
                timespec="seconds"
            )
            role = "user" if n % 2 == 0 else "assistant"
            text = (
                "A question about the notes."
                if role == "user"
                else "An answer from the notes."
            )
            messages.append(
                {"role": role, "text": text, "created_at": at, "sources": []}
            )
        out.append(
            {
                "title": title,
                "created_at": messages[0]["created_at"],
                "messages": messages,
            }
        )
    return out


# ===== B. seed (edit): put the app in a good-looking state ================================================
def seed(url: str, stub_port: int) -> None:
    """Runs once after the app is up and before the browser opens. Use the app's API/CLI, not the UI."""
    api = httpx.Client(base_url=url)
    assert api.post("/login", data={"password": PASSWORD}).status_code == 303
    demo = json.loads((ROOT / "demo" / "compass-demo.json").read_text("utf-8"))
    # dates relative to today: the newest demo note is always "yesterday"
    newest = max(datetime.fromisoformat(n["created_at"]) for n in demo["notes"])
    shift = datetime.now(UTC) - newest - timedelta(days=1)
    for note in demo["notes"]:
        note["created_at"] = (
            datetime.fromisoformat(note["created_at"]) + shift
        ).isoformat(timespec="seconds")
    demo["conversations"] = conversations()
    r = api.post("/api/import", json=demo)
    assert r.status_code == 200, r.text
    settings = {  # switch AI on and point it at the stub
        "theme": "dark",
        "ai_enabled": True,
        "ai_connection": "local",
        "ai_address": f"127.0.0.1:{stub_port}",
        "ai_model_local": "llama3.1",
        "ai_embed_model_local": "nomic-embed-text",
    }
    assert api.put("/api/settings", json=settings).status_code == 200
    with api.stream(
        "POST", "/api/ai/index"
    ) as r:  # build the chat index now, not at the first question
        assert r.status_code == 200 and '"error"' not in "".join(r.iter_lines())
    study(api)


def study(api: httpx.Client) -> None:
    """Study mode: questions for two categories (the rest stay without, so the page says so) and a few
    right answers, so the progress bars have something to show."""
    ids = {c["name"]: c["id"] for c in api.get("/api/categories").json()}
    for name in ("Databases", "Algorithms", "Learning", "Programming", "Health"):
        r = api.post("/api/study/generate", params={"category": ids[name]})
        assert r.status_code == 200 and r.json()["failed"] == 0, r.text
    right = {  # question -> the texts of its right options
        q: [o[i] for i in c] for cards in STUDY.values() for q, o, c, _ in cards
    }
    for name, answered in (("Databases", 6), ("Algorithms", 4)):
        for card in api.get(f"/api/study/{ids[name]}/batches/0").json()[:answered]:
            choice = [
                k
                for k, text in enumerate(card["options"])
                if text in right[card["question"]]
            ]
            r = api.post(
                f"/api/study/cards/{card['id']}/answer", json={"choice": choice}
            )
            assert r.status_code == 200 and r.json()["correct"], r.text


def load_file(page: Page) -> None:
    """Sends a text file to Load Data and waits for the proposed notes."""
    page.locator("#wordfile").set_input_files(
        files={
            "name": "team-notes.txt",
            "mimeType": "text/plain",
            "buffer": IMPORT_FILE.encode(),
        }
    )
    expect(page.locator("#wordreview")).to_contain_text("Select all")
    expect(page.locator("#wordreview .wnote")).to_have_count(len(IMPORTED))


# ===== C. steps (edit): the screenshots ====================================================================
def open_note(page: Page, title: str) -> None:
    page.locator("#results").get_by_role(
        "button", name=re.compile(re.escape(title))
    ).click()
    page.locator("#detail").get_by_role("heading", name=title).wait_for()


def steps(page: Page, url: str) -> None:
    """`page` is a fresh browser page. Log in, drive the UI, call shot(page, "name") for each image."""
    page.goto("/login")
    page.get_by_placeholder("Password").fill(PASSWORD)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url(f"{url}/")
    detail = page.locator("#detail")

    # AI (top priority): summary, then translation of a Polish note
    open_note(page, "B-trees from the inside (a long note)")
    detail.get_by_role("button", name="Summarize", exact=True).click()
    expect(detail.get_by_role("heading", name="Key points")).to_be_visible()
    shot(page, "ai-summary")

    open_note(page, "4-week training plan")
    detail.get_by_role("button", name="Translate EN→PL").click()
    expect(detail.get_by_role("heading", name="Tydzień 1 i 2")).to_be_visible()
    shot(page, "ai-translate")

    # chat with the notes: a question, a streamed answer with sources
    page.get_by_role("button", name="Ask", exact=True).click()
    page.get_by_placeholder("Ask a question about your notes…").fill(CHAT_QUESTION)
    page.get_by_role("button", name="Send").click()
    expect(detail.get_by_text("Sources", exact=True)).to_be_visible()
    shot(page, "ai-chat")

    # manage conversations: everything older than 30 days selected, ready to delete
    chat = page.locator(".chatcard")
    chat.get_by_role("button", name="Manage conversations").click()
    chat.get_by_role("button", name="Select older than 30 days").click()
    expect(chat.get_by_text("Selected: 4")).to_be_visible()
    shot(page, "ai-chat-manage")
    chat.get_by_role("button", name="Manage conversations").click()

    # the shortcut window (the keyboard icon in the side panel, or the ? key)
    page.get_by_role("button", name="Show keyboard shortcuts").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    shot(page, "shortcuts")
    page.keyboard.press("Escape")

    # related notes: under an open note, from the vectors the index already holds (no model call)
    open_note(page, "Quick SQL notes")
    expect(detail.get_by_text("Related notes", exact=True)).to_be_visible()
    shot(page, "related-notes")

    # list with the side panel, then typo-tolerant search
    open_note(page, "Cheatsheet: Git and Docker")
    shot(page, "list")
    with page.expect_response(lambda r: "q=indxe" in r.url):
        page.get_by_placeholder("Search…").fill("indxe")
    expect(page.locator("#results").get_by_role("button").first).to_contain_text(
        "index"
    )
    shot(page, "search")
    page.get_by_placeholder("Search…").fill("")

    # editor
    open_note(page, "Cheatsheet: Git and Docker")
    detail.get_by_role("button", name="Edit", exact=True).click()
    page.get_by_placeholder("Title").wait_for()
    shot(page, "editor")

    # study mode: the overview of the categories, then a question (translated, answered)
    page.get_by_role("link", name="Study mode").click()
    expect(page.get_by_role("heading", name="Study mode", level=1)).to_be_visible()
    expect(page.get_by_text("Mastered: 6 of 12")).to_be_visible()
    shot(page, "study-overview")
    page.locator("#studynav").get_by_role(
        "button", name=re.compile("Databases")
    ).click()
    # the batch is partly answered, so Start became Continue: the shot wants every question
    page.get_by_role("button", name="More actions").first.click()
    page.get_by_role("button", name="From the start (all questions)").click()
    skip = page.get_by_role("button", name="Skip")
    expect(page.get_by_text("1 / 10")).to_be_visible()  # the batch is loaded
    for _ in range(10):  # to the question the shot is about
        if page.get_by_text(STUDY_SHOWN).count():
            break
        skip.click()
    expect(page.get_by_text(STUDY_SHOWN)).to_be_visible()
    # a hint before checking: the drawer opens with the AI tab only
    page.get_by_role("button", name="AI hint").click()
    drawer = page.get_by_label("Help panel for the question")
    drawer.get_by_role("button", name="Point me in the right direction").click()
    expect(drawer.get_by_text(STUDY_HINT)).to_be_visible()
    shot(page, "study-hint")
    page.keyboard.press("Escape")  # close the drawer for the plain question shot
    expect(drawer).to_be_hidden()
    page.get_by_label("LEFT JOIN").check()  # the label also holds the key letter
    page.get_by_role("button", name="Check").click()
    expect(
        page.get_by_text("LEFT JOIN does not lose rows from the left side.")
    ).to_be_visible()
    shot(page, "study-question")
    # after checking: the note beside the question, then a talk about it
    page.get_by_role("button", name="Note: SQL joins in a nutshell").click()
    expect(drawer.get_by_text("LEFT JOIN: every row from the left")).to_be_visible()
    shot(page, "study-note")
    drawer.get_by_role("tab", name="Ask AI").click()
    drawer.get_by_label("Ask about this question…").fill("Why is this answer right?")
    drawer.get_by_role("button", name="Send").click()  # the talk goes on after the hint
    expect(drawer.get_by_text(STUDY_WHY)).to_be_visible()
    shot(page, "study-ask-ai")

    # settings
    page.goto("/settings")
    page.get_by_role("heading", name="Settings", level=1).wait_for()
    shot(page, "settings")
    page.goto("/settings#load")
    load_file(page)
    page.locator("#load").scroll_into_view_if_needed()
    shot(page, "ai-import")
    page.goto("/settings#ai")
    page.reload()
    expect(page.locator("#ai-status")).not_to_be_empty()
    page.locator("#ai").scroll_into_view_if_needed()
    shot(page, "ai-settings")

    # the Trash: deleted notes wait there until they are restored or deleted for good
    for title in (
        "Weekend shopping",
        "Idea: a shared shopping list",
        "Packing list (weekend)",
    ):
        found = page.request.get("/api/notes", params={"q": title}).json()
        note = next(n for n in found if n["title"] == title)
        assert page.request.delete(f"/api/notes/{note['id']}").status == 204
    page.goto("/")
    page.get_by_role("button", name=re.compile(r"^Trash")).click()
    expect(
        page.locator("#detail").get_by_role("button", name="Restore", exact=True)
    ).to_be_visible()
    shot(page, "trash")


# ===== GENERIC RUNNER (do not edit when reusing) ============================================================
def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def shot(page: Page, name: str) -> None:
    """One file per screen, used by both the README and the project page."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=OUT_DIR / f"{name}.png")
    print("saved", name)


def main() -> None:
    stub = ThreadingHTTPServer(
        ("127.0.0.1", 0), FakeModel
    )  # drop with FakeModel if unused
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    port = free_port()
    url = f"http://127.0.0.1:{port}"
    server = subprocess.Popen(
        [a.replace("{port}", str(port)) for a in START_CMD],
        env=env(tempfile.mkdtemp()),
        cwd=ROOT,
    )
    try:
        for _ in range(150):  # up to ~30 s
            if server.poll() is not None:
                raise RuntimeError("the app exited before it was ready")
            try:
                if httpx.get(url + HEALTH_PATH, timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        else:
            raise RuntimeError(f"{url}{HEALTH_PATH} never answered 200")
        seed(url, stub.server_address[1])
        with sync_playwright() as p:
            browser = p.chromium.launch()
            context = browser.new_context(
                base_url=url,
                viewport=VIEWPORT,
                locale=LOCALE,
                color_scheme=COLOR_SCHEME,
                reduced_motion="reduce",
            )
            steps(context.new_page(), url)
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
        stub.shutdown()


if __name__ == "__main__":
    main()
