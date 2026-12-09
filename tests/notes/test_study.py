import sqlite3

import pytest
from fastapi.testclient import TestClient

from compass import notes
from compass.db import connect, db_path
from compass.notes import categories, study, summaries


def note(title: str, body: str = "text", category: int | None = None) -> notes.Note:
    return notes.create_note(title, body, category_id=category)


def cards_for(n: notes.Note, count: int, right: list[int] | None = None) -> None:
    """`count` questions of three options; option 0 is right unless `right` says otherwise."""
    pairs = [
        (f"Q{i}", ["one", "two", "three"], right or [0], f"why {i}")
        for i in range(count)
    ]
    assert study.replace_for_note(n.id, pairs, summaries.digest(n.title, n.body))


def test_cards_are_cut_into_batches_of_ten_with_a_short_last_one() -> None:
    a, b = note("a"), note("b")
    cards_for(a, 8)
    cards_for(b, 7)
    got = study.batches(1)
    assert [(x.n, x.total, x.known) for x in got] == [(0, 10, 0), (1, 5, 0)]
    first = study.cards(1, 0)
    assert [c.question for c in first][:8] == [
        f"Q{i}" for i in range(8)
    ]  # note a first
    assert len(study.cards(1, 1)) == 5 and study.cards(1, 2) == []


def test_the_batch_size_is_a_ceiling_a_batch_may_be_smaller() -> None:
    cards_for(note("a"), 8)
    cards_for(note("b"), 7)
    assert [x.total for x in study.batches(1, 4)] == [4, 4, 4, 3]
    assert [len(study.cards(1, n, 4)) for n in range(5)] == [4, 4, 4, 3, 0]
    assert max(x.total for x in study.batches(1)) == study.BATCH == 10


def test_a_batch_is_titled_after_its_notes() -> None:
    for name in ("Docker", "Volumes", "Networks", "Images", "Compose"):
        cards_for(note(name), 2)
    cards_for(note("x" * 80), 1)  # a long title is cut
    first, second = study.batches(1)
    assert first.title == "Docker, Volumes, Networks +2"  # 5 notes, 3 named
    assert second.title.startswith("x" * 30) and second.title.endswith("…")
    assert len(second.title) == study.TITLE_CHARS


def test_a_card_hides_the_right_answer_and_says_if_several_are_right() -> None:
    cards_for(note("single"), 1)
    cards_for(note("many"), 1, right=[0, 2])
    one, many = study.cards(1, 0)
    assert (one.multiple, many.multiple) == (False, True)
    assert "correct" not in one.model_dump() and one.options == ["one", "two", "three"]


def test_an_answer_is_right_only_when_the_chosen_set_is_the_right_set() -> None:
    cards_for(note("a"), 1)
    cards_for(note("b"), 1, right=[0, 2])
    one, many = study.cards(1, 0)
    ok = study.answer(one.id, [0])
    assert ok and ok.correct and ok.right == [0] and ok.explanation == "why 0"
    for wrong in ([1], [0, 1], []):
        bad = study.answer(one.id, wrong)
        assert bad and not bad.correct and bad.right == [0]  # it says what was right
    assert not study.answer(many.id, [0]).correct  # type: ignore[union-attr]
    assert study.answer(many.id, [2, 0, 0]).correct  # type: ignore[union-attr]  # order and repeats do not matter
    assert study.answer(9999, [0]) is None


def test_an_answer_names_its_note_until_the_note_is_trashed() -> None:
    n = note("Docker – Volumes")
    cards_for(n, 1)
    (card,) = study.cards(1, 0)
    got = study.answer(card.id, [0])
    assert got and (got.note_id, got.note_title) == (n.id, "Docker – Volumes")
    notes.delete_note(n.id)
    gone = study.answer(card.id, [0])
    assert gone and (gone.note_id, gone.note_title) == (None, None)


def test_the_last_answer_decides_if_a_card_is_known() -> None:
    cards_for(note("a"), 2)
    first, second = study.cards(1, 0)
    study.answer(first.id, [0])
    study.answer(second.id, [0])
    assert study.batches(1)[0].known == 2
    study.answer(second.id, [1])  # a later mistake takes it back
    assert study.batches(1)[0].known == 1


def test_progress_is_reset_by_batch_or_category() -> None:
    cards_for(note("a"), 12)
    for c in study.cards(1, 0)[:4] + study.cards(1, 1):
        study.answer(c.id, [0])
    assert [b.known for b in study.batches(1)] == [4, 2]
    study.reset(1, batch=1)
    assert [b.known for b in study.batches(1)] == [4, 0]
    study.reset(1)
    assert [b.known for b in study.batches(1)] == [0, 0]
    assert sum(b.total for b in study.batches(1)) == 12  # the cards stay


def test_categories_are_separate() -> None:
    other = categories.create("Other")
    a, b = note("a"), note("b", category=other.id)
    cards_for(a, 3)
    cards_for(b, 2)
    assert study.batches(1)[0].total == 3 and study.batches(other.id)[0].total == 2
    study.reset(other.id)
    study.clear(other.id)
    assert study.batches(other.id) == [] and study.batches(1)[0].total == 3
    study.clear()
    assert study.batches(1) == []


def test_a_note_without_cards_is_listed_only_when_it_has_text() -> None:
    a, b = note("a"), note("empty", "  ")
    assert [x[0] for x in study.sources(1)] == [a.id]
    cards_for(a, 2)
    assert study.sources(1) == [] and b.id
    assert [x[0] for x in study.sources(1, every=True)] == [a.id]


def test_replacing_cards_drops_old_progress_and_edits_make_cards_stale() -> None:
    n = note("a")
    cards_for(n, 2)
    study.answer(study.cards(1, 0)[0].id, [0])
    assert not any(c.stale for c in study.cards(1, 0))
    notes.update_note(n.id, "a", "changed")
    assert all(c.stale for c in study.cards(1, 0))
    assert (
        study.overview([1])[0].stale == 1 and study.overview([1])[0].known == 1
    )  # notes, not cards
    cards_for(n, 3)
    assert [b.known for b in study.batches(1)] == [0]


def test_trashed_notes_vanish_and_a_gone_note_takes_no_cards() -> None:
    n = note("a")
    cards_for(n, 2)
    notes.delete_note(n.id)
    assert study.batches(1) == []
    assert not study.replace_for_note(9999, [("q", ["a", "b"], [0], "")], "h")


def test_the_first_version_of_the_table_is_replaced_by_the_new_one() -> None:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    old = sqlite3.connect(path)
    old.execute(
        "CREATE TABLE study_cards(id INTEGER PRIMARY KEY, note_id INTEGER NOT NULL, "
        "question TEXT NOT NULL, answer TEXT NOT NULL, source_hash TEXT NOT NULL, "
        "known INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)"
    )
    old.execute("INSERT INTO study_cards VALUES (1, 1, 'q', 'a', 'h', 0, 't')")
    old.commit()
    old.close()
    conn = connect()  # opening the database migrates it
    try:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(study_cards)")}
        assert {"options", "correct", "explanation"} <= columns
        assert "answer" not in columns
        assert conn.execute("SELECT count(*) FROM study_cards").fetchone()[0] == 0
    finally:
        conn.close()
    cards_for(note("a"), 1)  # and it works
    assert study.batches(1)[0].total == 1


@pytest.mark.parametrize("chosen", [[], [5], [-1]])
def test_a_choice_outside_the_options_is_simply_wrong(chosen: list[int]) -> None:
    cards_for(note("a"), 1)
    result = study.answer(study.cards(1, 0)[0].id, chosen)
    assert result and not result.correct


def test_the_study_batch_setting_sets_the_batch_size(authed: TestClient) -> None:
    cards_for(note("a"), 8)
    assert [b["total"] for b in authed.get("/api/study/1/batches").json()] == [8]
    assert authed.put("/api/settings", json={"study_batch": 3}).status_code == 200
    assert [b["total"] for b in authed.get("/api/study/1/batches").json()] == [3, 3, 2]
    assert len(authed.get("/api/study/1/batches/2").json()) == 2
