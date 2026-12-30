"""Server-side settings: a small registry of known keys stored as JSON in the `settings` table.

Adding a setting means adding a key to `SPEC` (default + validator), an i18n label and a test.
A value that is missing (or damaged in the table) reads as its default. An update is validated as
a whole before anything is written, so a bad key changes nothing.
"""

import json
from collections.abc import Callable
from dataclasses import dataclass

from compass import notes
from compass.db import session


class SettingError(Exception):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


@dataclass(frozen=True)
class Setting:
    default: object
    valid: Callable[[object], bool]


def _choice(*options: str) -> Callable[[object], bool]:
    return lambda v: isinstance(v, str) and v in options


def _int_between(low: int, high: int) -> Callable[[object], bool]:
    return lambda v: isinstance(v, int) and not isinstance(v, bool) and low <= v <= high


def _bool(v: object) -> bool:
    return isinstance(v, bool)


def _str(maxlen: int) -> Callable[[object], bool]:
    return lambda v: isinstance(v, str) and len(v) <= maxlen


SPEC: dict[str, Setting] = {
    "theme": Setting("dark", _choice("dark", "light")),
    "reader_size": Setting(17, _int_between(15, 22)),  # px, reading mode text size
    "reader_width": Setting(1, _int_between(0, 2)),  # 0 narrow, 1 medium, 2 wide
    "sort": Setting(
        "", _choice("", *notes.SORTS)
    ),  # the list order; "" = relevance / newest
    # AI (the key is never a setting: it lives in the OPENROUTER_API_KEY env var only)
    "ai_enabled": Setting(False, _bool),
    "ai_block_page": Setting(
        False, _bool
    ),  # blur and block the page while an AI job runs (Appearance)
    "show_related": Setting(
        True, _bool
    ),  # related notes under an open note (Appearance; only with AI on)
    "study_mode": Setting(
        True, _bool
    ),  # the study mode: its sidebar link and page (Appearance; only with AI on)
    "show_note_id": Setting(
        True, _bool
    ),  # the note id (#12) on an open note and on a note in the Trash
    "side_collapsed": Setting(
        False, _bool
    ),  # the sidebar folded to a strip of icons (desktop; the chevron or the [ key)
    "study_batch": Setting(
        10, _int_between(1, 10)
    ),  # most questions in one study batch (Appearance; 10 is the ceiling, a batch may hold fewer)
    "trash_days": Setting(
        0, _int_between(0, 365)
    ),  # days a note stays in the Trash before it is deleted for good; 0 = never (the default)
    "ai_connection": Setting("openrouter", _choice("openrouter", "local")),
    "ai_address": Setting("", _str(200)),  # used by the local connection only
    "ai_model_openrouter": Setting(
        "", _str(200)
    ),  # each connection keeps its own model
    "ai_model_local": Setting("", _str(200)),
    # the embedding model of each connection (chat retrieval); empty = keyword search only
    "ai_embed_model_openrouter": Setting("", _str(200)),
    "ai_embed_model_local": Setting("", _str(200)),
    # the vision model of each connection (reads images for import); empty = no image import
    "ai_vision_model_openrouter": Setting("", _str(200)),
    "ai_vision_model_local": Setting("", _str(200)),
    # let a local model "think" before it answers: better on hard questions, far slower
    "ai_thinking_local": Setting(False, _bool),
}


def defaults() -> dict[str, object]:
    return {key: spec.default for key, spec in SPEC.items()}


def current() -> dict[str, object]:
    """Every known setting with its effective value."""
    with session() as conn:
        rows = dict(conn.execute("SELECT key, value FROM settings").fetchall())
    result = defaults()
    for key, spec in SPEC.items():
        if key in rows:
            try:
                value = json.loads(rows[key])
            except ValueError:
                continue
            if spec.valid(value):
                result[key] = value
    return result


def update(patch: dict[str, object]) -> dict[str, object]:
    """Validate the whole patch, then write it in one transaction; returns the new settings."""
    for key, value in patch.items():
        spec = SPEC.get(key)
        if spec is None or not spec.valid(value):
            raise SettingError(key)
    if patch:
        with session() as conn, conn:
            for key, value in patch.items():
                conn.execute(
                    "INSERT INTO settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, json.dumps(value)),
                )
    return current()
