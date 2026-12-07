import os
import sqlite3
from collections.abc import Sequence
from contextlib import AbstractContextManager, closing
from datetime import UTC, datetime
from pathlib import Path

from compass.search import fold

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS notes(
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tags(
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS note_tags(
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (note_id, tag_id)
);
CREATE INDEX IF NOT EXISTS note_tags_tag ON note_tags(tag_id);
CREATE TABLE IF NOT EXISTS settings(
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS note_summaries(
    note_id INTEGER PRIMARY KEY REFERENCES notes(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL,
    source_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS study_cards(
    id INTEGER PRIMARY KEY,
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    options TEXT NOT NULL,
    correct TEXT NOT NULL,
    explanation TEXT NOT NULL DEFAULT '',
    source_hash TEXT NOT NULL,
    known INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS study_cards_note ON study_cards(note_id);
CREATE TABLE IF NOT EXISTS note_chunks(
    note_id INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    idx INTEGER NOT NULL,
    text TEXT NOT NULL,
    vec BLOB NOT NULL,
    model TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    PRIMARY KEY (note_id, idx)
);
CREATE TABLE IF NOT EXISTS conversations(
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS chat_messages(
    id INTEGER PRIMARY KEY,
    conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    text TEXT NOT NULL,
    sources TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS chat_messages_conversation ON chat_messages(conversation_id);
CREATE TABLE IF NOT EXISTS categories(
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    key TEXT NOT NULL UNIQUE,
    is_default INTEGER NOT NULL DEFAULT 0
);
"""

# Every note belongs to one category; row 1 is the built-in default ("Bez kategorii" /
# "Uncategorized"): its stored name is empty and the page shows the translated label.
DEFAULT_CATEGORY_ID = 1

# The search index holds *folded* text (see search.fold), one row per note, rowid = note id.
# It is created (and old databases migrated) by _ensure_index, not by SCHEMA.
FTS_VERSION = "2"


def db_path() -> Path:
    return Path(os.environ.get("COMPASS_DB_PATH", "data/compass.db"))


def index_note(
    conn: sqlite3.Connection, note_id: int, title: str, body: str, tags: Sequence[str]
) -> None:
    """(Re)write a note's row in the search index."""
    conn.execute("DELETE FROM notes_fts WHERE rowid = ?", (note_id,))
    conn.execute(
        "INSERT INTO notes_fts(rowid, title, body, tags) VALUES (?, ?, ?, ?)",
        (note_id, fold(title), fold(body), fold(" ".join(tags))),
    )


def unindex_note(conn: sqlite3.Connection, note_id: int) -> None:
    conn.execute("DELETE FROM notes_fts WHERE rowid = ?", (note_id,))


def _index_version(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = 'fts_version'").fetchone()
    return None if row is None else str(row[0])


def _ensure_index(conn: sqlite3.Connection) -> None:
    """Create the folded index, rebuilding it once for databases made by older versions."""
    if _index_version(conn) == FTS_VERSION:
        return
    conn.execute("BEGIN IMMEDIATE")
    try:
        if (
            _index_version(conn) != FTS_VERSION
        ):  # re-check: another connection may have won
            conn.execute("DROP TABLE IF EXISTS notes_vocab")
            conn.execute("DROP TABLE IF EXISTS notes_fts")
            conn.execute("CREATE VIRTUAL TABLE notes_fts USING fts5(title, body, tags)")
            conn.execute(
                "CREATE VIRTUAL TABLE notes_vocab USING fts5vocab(notes_fts, 'row')"
            )
            rows = conn.execute(
                "SELECT n.id, n.title, n.body, (SELECT group_concat(t.name, char(10)) "
                "FROM note_tags nt JOIN tags t ON t.id = nt.tag_id WHERE nt.note_id = n.id) "
                "FROM notes n WHERE n.deleted_at IS NULL"
            ).fetchall()
            for note_id, title, body, tags in rows:
                index_note(conn, note_id, title, body, tags.split("\n") if tags else [])
            conn.execute(
                "INSERT OR REPLACE INTO meta(key, value) VALUES ('fts_version', ?)",
                (FTS_VERSION,),
            )
        conn.commit()
    except BaseException:
        conn.rollback()
        raise


def _ensure_categories(conn: sqlite3.Connection) -> None:
    """Create the default category and, once, add `notes.category_id` (existing notes get 1).

    The column has no REFERENCES clause: SQLite cannot add one together with NOT NULL DEFAULT
    while foreign keys are on. Validity is enforced in `categories.py`, and a category can only
    be deleted when no note uses it.
    """
    conn.execute(
        "INSERT OR IGNORE INTO categories(id, name, key, is_default) VALUES (?, '', '', 1)",
        (DEFAULT_CATEGORY_ID,),
    )
    columns = {row[1] for row in conn.execute("PRAGMA table_info(notes)")}
    if "category_id" not in columns:
        try:
            conn.execute(
                "ALTER TABLE notes ADD COLUMN category_id INTEGER NOT NULL "
                f"DEFAULT {DEFAULT_CATEGORY_ID}"
            )
        except sqlite3.OperationalError as problem:
            if "duplicate column" not in str(
                problem
            ):  # another connection won the race
                raise
    conn.execute("CREATE INDEX IF NOT EXISTS notes_category ON notes(category_id)")
    conn.commit()


def _ensure_trash(conn: sqlite3.Connection) -> None:
    """Add the Trash columns to `notes` once: `deleted_at` (set while a note is in the Trash) and
    `trash_tags` (its tags, a JSON list, kept there because a trashed note has no tag links).
    """
    columns = {row[1] for row in conn.execute("PRAGMA table_info(notes)")}
    for name, definition in (
        ("deleted_at", "TEXT"),
        ("trash_tags", "TEXT NOT NULL DEFAULT '[]'"),
    ):
        if name in columns:
            continue
        try:
            conn.execute(f"ALTER TABLE notes ADD COLUMN {name} {definition}")
        except sqlite3.OperationalError as problem:
            if "duplicate column" not in str(
                problem
            ):  # another connection won the race
                raise
    conn.execute("CREATE INDEX IF NOT EXISTS notes_deleted ON notes(deleted_at)")
    conn.commit()


def _ensure_study(conn: sqlite3.Connection) -> None:
    """The first study cards were plain question/answer pairs (column `answer`); they cannot become
    multiple-choice questions, so that table is dropped and made again (they are written again by one
    click, the progress on them is lost)."""
    if "answer" in {row[1] for row in conn.execute("PRAGMA table_info(study_cards)")}:
        conn.execute("DROP TABLE study_cards")
        conn.executescript(SCHEMA)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


_ready: set[Path] = set()  # databases whose schema is already checked in this process


def connect() -> sqlite3.Connection:
    """A new connection. The schema is created and migrated once per database file per process."""
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")  # off by default; cascades need it
    if path not in _ready or not path.exists():  # a deleted file needs its schema again
        conn.executescript(SCHEMA)
        _ensure_study(conn)
        _ensure_categories(conn)
        _ensure_trash(conn)  # before the index: it is built from the live notes only
        _ensure_index(conn)
        _ready.add(path)
    return conn


def session() -> AbstractContextManager[sqlite3.Connection]:
    """`with session() as conn:` closes the connection at the end; commit what must be kept."""
    return closing(connect())
