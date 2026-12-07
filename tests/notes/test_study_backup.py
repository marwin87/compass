"""Study questions in the backup: the `study` field of a note in the export file."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from compass import ai
from compass.notes import study, summaries


def add(c: TestClient, title: str, body: str = "text") -> int:
    r = c.post("/api/notes", json={"title": title, "body": body, "tags": []})
    assert r.status_code == 201
    return int(r.json()["id"])


def write(note_id: int, title: str, body: str, count: int = 2) -> None:
    cards = [
        (f"{title} Q{i}", ["one", "two", "three"], [i % 3], f"why {i}")
        for i in range(count)
    ]
    assert study.replace_for_note(note_id, cards, summaries.digest(title, body))


def export(c: TestClient) -> dict[str, Any]:
    document: dict[str, Any] = c.get("/api/export").json()
    return document


def restore(c: TestClient, document: object) -> Any:
    return c.post("/api/import", content=json.dumps(document))


def questions(c: TestClient) -> list[tuple[str, list[str], bool, bool]]:
    """(question, options, known, stale) of every category, in study order."""
    out = []
    for cat in c.get("/api/study").json():
        for n in range(len(c.get(f"/api/study/{cat['category_id']}/batches").json())):
            for card in c.get(f"/api/study/{cat['category_id']}/batches/{n}").json():
                out.append(
                    (card["question"], card["options"], card["known"], card["stale"])
                )
    return out


def test_the_limits_match_the_ones_the_model_is_held_to() -> None:
    assert (study.MAX_QUESTION, study.MAX_OPTION, study.MAX_OPTIONS) == (
        ai.MAX_QUESTION,
        ai.MAX_OPTION,
        ai.MAX_OPTIONS,
    )
    assert study.MAX_EXPLANATION == ai.MAX_EXPLANATION
    assert study.MAX_PER_NOTE >= ai.MAX_CARDS


def test_export_carries_questions_only_for_notes_that_have_them(
    authed: TestClient,
) -> None:
    with_q, without = add(authed, "a"), add(authed, "b")
    write(with_q, "a", "text")
    by_id = {n["id"]: n for n in export(authed)["notes"]}
    cards = by_id[with_q]["study"]
    assert [c["question"] for c in cards] == ["a Q0", "a Q1"]
    assert cards[0]["correct"] == [0] and cards[0]["explanation"] == "why 0"
    assert cards[0]["known"] is False and cards[0]["stale"] is False
    assert "study" not in by_id[without]  # a file without questions stays as it was


def test_a_backup_brings_the_questions_back_with_progress_and_staleness(
    authed: TestClient,
) -> None:
    fresh, edited = add(authed, "fresh"), add(authed, "edited")
    write(fresh, "fresh", "text", 3)
    write(edited, "edited", "text", 2)
    authed.put(
        f"/api/notes/{edited}", json={"title": "edited", "body": "new", "tags": []}
    )
    first = authed.get("/api/study/1/batches/0").json()[0]
    assert authed.post(
        f"/api/study/cards/{first['id']}/answer", json={"choice": [0]}
    ).json()["correct"]
    before = questions(authed)
    assert any(known for _, _, known, _ in before)
    assert any(stale for *_, stale in before) and not all(s for *_, s in before)

    backup = authed.get("/api/export").text
    assert authed.delete("/api/data").status_code == 204
    assert questions(authed) == []
    assert authed.post("/api/import", content=backup).status_code == 200
    assert (
        questions(authed) == before
    )  # the same questions, order, progress and staleness


def test_importing_a_file_without_questions_removes_the_old_ones(
    authed: TestClient,
) -> None:
    n = add(authed, "a")
    write(n, "a", "text")
    document = export(authed)
    for item in document["notes"]:
        item.pop("study")
    assert restore(authed, document).status_code == 200
    assert questions(authed) == []


def test_the_trash_is_not_exported_with_its_questions(authed: TestClient) -> None:
    n = add(authed, "a")
    write(n, "a", "text")
    authed.delete(f"/api/notes/{n}")
    assert export(authed)["notes"] == []


GOOD: dict[str, Any] = {
    "question": "q",
    "options": ["a", "b"],
    "correct": [0],
    "explanation": "",
    "known": False,
    "created_at": "2026-01-01T00:00:00+00:00",
    "stale": False,
}


def card(**changed: object) -> list[dict[str, Any]]:
    return [{**GOOD, **changed}]


def document(study_field: object) -> dict[str, Any]:
    note = {"title": "A", "body": "x", "tags": [], "created_at": GOOD["created_at"]}
    return {
        "format": "compass-export",
        "count": 1,
        "notes": [{**note, "study": study_field}],
    }


@pytest.mark.parametrize(
    "bad",
    [
        "not a list",
        ["not an object"],
        [{"question": "q"}],
        card(options=["only"]),
        card(options=["a", "a"]),
        card(options=["a", ""]),
        card(options=["a", 1]),
        card(options=["a"] * 7),
        card(correct=[]),
        card(correct=[2]),
        card(correct=[-1]),
        card(correct=[0, 1]),  # every option right
        card(correct=[0, 0]),
        card(correct=[True]),
        card(correct=["0"]),
        card(question=" "),
        card(question="q" * (study.MAX_QUESTION + 1)),
        card(explanation=None),
        card(known="yes"),
        card(stale=1),
        card(created_at="yesterday"),
        card() * (study.MAX_PER_NOTE + 1),
    ],
)
def test_a_bad_question_refuses_the_whole_file_and_changes_nothing(
    authed: TestClient, bad: object
) -> None:
    keep = add(authed, "keep")
    write(keep, "keep", "text")
    r = restore(authed, document(bad))
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == {"code": "invalid_note", "index": 1, "field": "study"}
    assert [q[0] for q in questions(authed)] == [
        "keep Q0",
        "keep Q1",
    ]  # nothing changed
    assert restore(authed, document(card())).status_code == 200  # a good one passes
