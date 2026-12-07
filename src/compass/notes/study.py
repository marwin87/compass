"""Multiple-choice study questions written by the model from the notes (table `study_cards`).

A card belongs to a note and goes away with it. Batches are not stored: the cards of a category are
sorted (oldest note first) and cut into runs of BATCH, so a reset or a regeneration needs no
migration; a batch is titled after the notes its cards come from. A card remembers a digest of the
note it was written from, so it can say it is *stale* once the note has been edited (it stays, until
someone regenerates). The right answers never leave the server before the user has answered: the
server grades (`answer`) and keeps the result as the card's `known` flag.
"""

import json
import sqlite3

from pydantic import BaseModel

from compass.db import now, session
from compass.notes.summaries import digest

BATCH = 10
TITLE_NOTES = 3  # note titles named in a batch title
TITLE_CHARS = 40

# question, options, indexes of the right ones, explanation
NewCard = tuple[str, list[str], list[int], str]


class Card(BaseModel):
    id: int
    question: str
    options: list[str]
    multiple: (
        bool  # several right options: the page shows checkboxes, not radio buttons
    )
    known: bool  # the last answer was right
    stale: bool  # the note changed after this card was written


class Batch(BaseModel):
    n: int
    total: int
    known: int
    title: str  # the notes it draws from, e.g. "Docker, Volumes +1"


class Progress(BaseModel):
    category_id: int
    total: int
    known: int
    stale: int  # notes edited since their cards were written
    notes: int  # notes that have a text but no card yet


class Result(BaseModel):
    correct: bool
    right: list[int]
    explanation: str


_ORDERED = (
    "SELECT c.id, c.question, c.options, c.correct, c.known, c.source_hash, n.title, n.body "
    "FROM study_cards c JOIN notes n ON n.id = c.note_id AND n.deleted_at IS NULL "
    "WHERE n.category_id = ? ORDER BY n.created_at, n.id, c.id"
)


def _ordered(category_id: int) -> list[tuple[Card, str]]:
    """Every card of a category in study order, with the title of its note."""
    with session() as conn:
        rows = conn.execute(_ORDERED, (category_id,)).fetchall()
    return [
        (
            Card(
                id=r[0],
                question=r[1],
                options=json.loads(r[2]),
                multiple=len(json.loads(r[3])) > 1,
                known=bool(r[4]),
                stale=r[5] != digest(r[6], r[7]),
            ),
            r[6],
        )
        for r in rows
    ]


def replace_for_note(note_id: int, cards: list[NewCard], source_hash: str) -> bool:
    """Swap the cards of a note for new ones (their progress is lost). False: the note is gone."""
    created_at = now()
    try:
        with session() as conn, conn:
            conn.execute("DELETE FROM study_cards WHERE note_id = ?", (note_id,))
            conn.executemany(
                "INSERT INTO study_cards(note_id, question, options, correct, explanation, "
                "source_hash, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        note_id,
                        q,
                        json.dumps(options),
                        json.dumps(right),
                        why,
                        source_hash,
                        created_at,
                    )
                    for q, options, right, why in cards
                ],
            )
    except sqlite3.IntegrityError:  # the note was deleted meanwhile
        return False
    return True


def sources(category_id: int, every: bool = False) -> list[tuple[int, str, str]]:
    """(id, title, body) of the live notes of a category that have a text and (unless `every`) no card."""
    missing = (
        ""
        if every
        else "AND NOT EXISTS (SELECT 1 FROM study_cards c WHERE c.note_id = n.id) "
    )
    with session() as conn:
        rows = conn.execute(
            "SELECT n.id, n.title, n.body FROM notes n "
            "WHERE n.category_id = ? AND n.deleted_at IS NULL AND trim(n.body) != '' "
            + missing
            + "ORDER BY n.created_at, n.id",
            (category_id,),
        ).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


def clear(category_id: int | None = None) -> None:
    """Drop the cards of one category, or of every category (the progress goes with them)."""
    with session() as conn, conn:
        if category_id is None:
            conn.execute("DELETE FROM study_cards")
        else:
            conn.execute(
                "DELETE FROM study_cards WHERE note_id IN "
                "(SELECT id FROM notes WHERE category_id = ?)",
                (category_id,),
            )


def _title(titles: list[str]) -> str:
    """Up to TITLE_NOTES distinct note titles, in order, then how many more there are."""
    seen = list(dict.fromkeys(t.strip() or "…" for t in titles))
    named = ", ".join(
        t if len(t) <= TITLE_CHARS else t[: TITLE_CHARS - 1] + "…"
        for t in seen[:TITLE_NOTES]
    )
    return named + (f" +{len(seen) - TITLE_NOTES}" if len(seen) > TITLE_NOTES else "")


def batches(category_id: int) -> list[Batch]:
    rows = _ordered(category_id)
    return [
        Batch(
            n=i // BATCH,
            total=len(run := rows[i : i + BATCH]),
            known=sum(c.known for c, _ in run),
            title=_title([t for _, t in run]),
        )
        for i in range(0, len(rows), BATCH)
    ]


def cards(category_id: int, n: int) -> list[Card]:
    return [c for c, _ in _ordered(category_id)[n * BATCH : (n + 1) * BATCH]]


def answer(card_id: int, choice: list[int]) -> Result | None:
    """Grade an answer (the set of chosen options must equal the set of right ones), keep the result as
    the card's `known` and say what was right. None: no such card."""
    with session() as conn, conn:
        row = conn.execute(
            "SELECT correct, explanation FROM study_cards WHERE id = ?", (card_id,)
        ).fetchone()
        if row is None:
            return None
        right: list[int] = json.loads(row[0])
        ok = sorted(set(choice)) == right
        conn.execute(
            "UPDATE study_cards SET known = ? WHERE id = ?", (int(ok), card_id)
        )
    return Result(correct=ok, right=right, explanation=row[1])


def card_text(card_id: int) -> tuple[str, list[str], str] | None:
    """(question, options, explanation) of a card, for translating it. None: no such card."""
    with session() as conn:
        row = conn.execute(
            "SELECT question, options, explanation FROM study_cards WHERE id = ?",
            (card_id,),
        ).fetchone()
    return None if row is None else (row[0], json.loads(row[1]), row[2])


def reset(category_id: int, batch: int | None = None) -> None:
    """Mark the cards of a category (or of one batch of it) as not known; the cards stay."""
    run = (
        [c for c, _ in _ordered(category_id)]
        if batch is None
        else cards(category_id, batch)
    )
    with session() as conn, conn:
        conn.executemany(
            "UPDATE study_cards SET known = 0 WHERE id = ?", [(c.id,) for c in run]
        )


def _stale_notes(category_id: int) -> int:
    with session() as conn:
        rows = conn.execute(
            "SELECT DISTINCT n.id, c.source_hash, n.title, n.body "
            "FROM study_cards c JOIN notes n ON n.id = c.note_id AND n.deleted_at IS NULL "
            "WHERE n.category_id = ?",
            (category_id,),
        ).fetchall()
    return len({r[0] for r in rows if r[1] != digest(r[2], r[3])})


def overview(category_ids: list[int]) -> list[Progress]:
    out = []
    for cid in category_ids:
        cs = [c for c, _ in _ordered(cid)]
        out.append(
            Progress(
                category_id=cid,
                total=len(cs),
                known=sum(c.known for c in cs),
                stale=_stale_notes(cid),
                notes=len(sources(cid)),
            )
        )
    return out
