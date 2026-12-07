# ruff: noqa: F811  (the `fake` fixture is imported from test_translate)
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from compass import ai
from tests.ai.test_translate import (
    Fake,
    add,
    fake,  # noqa: F401  (the fixture, for pytest)
    setup_ai,
)

QUESTION: dict[str, Any] = {
    "question": "What runs containers?",
    "options": ["Docker", "Excel", "Word"],
    "correct": [0],
    "explanation": "Docker runs them.",
}
CARDS = [QUESTION]


def generate(c: TestClient, category: int = 1, regenerate: bool = False) -> Any:
    return c.post(
        "/api/study/generate",
        params={"category": category, "regenerate": regenerate},
    )


def test_generates_once_and_regenerates_on_request(
    authed: TestClient, fake: Fake
) -> None:
    setup_ai(authed, fake)
    fake.reply = json.dumps(CARDS)
    add(authed, "Docker runs containers.")
    r = generate(authed)
    assert r.status_code == 200 and r.json() == {
        "added": 1,
        "failed": 0,
        "stopped": False,
    }
    (req,) = fake.requests
    system, user = (m["content"] for m in req["body"]["messages"])
    assert "multiple-choice" in system and user == "# T\n\nDocker runs containers."
    assert generate(authed).json() == {
        "added": 0,
        "failed": 0,
        "stopped": False,
    }  # nothing new: no call
    assert len(fake.requests) == 1
    card = authed.get("/api/study/1/batches/0").json()[0]
    assert card["question"] == QUESTION["question"] and card["known"] is False
    assert sorted(card["options"]) == sorted(
        QUESTION["options"]
    )  # shuffled, not changed
    assert (
        card["multiple"] is False and "correct" not in card
    )  # no answer in the question
    answer = authed.post(
        f"/api/study/cards/{card['id']}/answer",
        json={"choice": [card["options"].index("Docker")]},
    )
    assert answer.json()["correct"] is True
    assert authed.get("/api/study").json()[0]["known"] == 1
    assert generate(authed, regenerate=True).json()["added"] == 1
    assert len(fake.requests) == 2
    assert authed.get("/api/study").json()[0]["known"] == 0  # progress dropped


def test_the_server_grades_and_says_what_was_right(
    authed: TestClient, fake: Fake
) -> None:
    setup_ai(authed, fake)
    fake.reply = json.dumps([{**QUESTION, "correct": [0, 2]}])
    add(authed, "x")
    generate(authed)
    card = authed.get("/api/study/1/batches/0").json()[0]
    assert card["multiple"] is True
    right = [i for i, o in enumerate(card["options"]) if o in ("Docker", "Word")]
    wrong = authed.post(
        f"/api/study/cards/{card['id']}/answer", json={"choice": right[:1]}
    ).json()
    assert wrong == {
        "correct": False,
        "right": right,
        "explanation": "Docker runs them.",
        "note_id": 1,
        "note_title": "T",
    }
    both = authed.post(
        f"/api/study/cards/{card['id']}/answer", json={"choice": right[::-1]}
    )
    assert both.json()["correct"] is True
    assert authed.get("/api/study/1/batches").json()[0]["known"] == 1


def test_a_fenced_reply_is_accepted_and_junk_is_a_failed_note(
    authed: TestClient, fake: Fake
) -> None:
    setup_ai(authed, fake)
    add(authed, "one")
    fake.reply = "```json\n" + json.dumps(CARDS) + "\n```"
    assert generate(authed).json() == {"added": 1, "failed": 0, "stopped": False}
    add(authed, "two")
    fake.reply = "Sorry, I cannot."
    assert generate(authed).json() == {"added": 0, "failed": 1, "stopped": False}
    assert authed.get("/api/study/1/batches").json()[0]["total"] == 1  # the first stays


def test_shuffling_keeps_the_right_options_right() -> None:
    reply = json.dumps(
        [
            {
                "question": "q",
                "options": ["a", "b", "c", "d"],
                "correct": [1, 3],
                "explanation": "e",
            }
        ]
    )
    seen = set()
    for _ in range(40):
        ((_, options, right, why),) = ai._cards(reply)
        assert sorted(options) == ["a", "b", "c", "d"] and why == "e"
        assert sorted(options[i] for i in right) == ["b", "d"]
        assert right == sorted(right)
        seen.add(tuple(options))
    assert len(seen) > 1  # the order really changes


def test_bad_questions_are_dropped_and_the_count_is_capped() -> None:
    good = {"question": "q", "options": ["a", "b"], "correct": [0]}
    bad: list[object] = [
        "x",
        {"question": "", "options": ["a", "b"], "correct": [0]},
        {**good, "options": ["a"]},  # one option is no choice
        {**good, "options": ["a", "a"]},  # twins
        {**good, "options": ["a", ""]},
        {**good, "options": ["a", 3]},
        {**good, "options": list("abcdefg")},  # too many
        {**good, "correct": []},
        {**good, "correct": [2]},  # outside the options
        {**good, "correct": [-1]},
        {**good, "correct": [True]},  # a bool is not an index
        {**good, "correct": [0, 0]},
        {**good, "correct": [0, 1]},  # everything right: nothing to choose
        {**good, "correct": "0"},
    ]
    got = ai._cards(json.dumps(bad + [good] * 20))
    assert len(got) == ai.MAX_CARDS
    assert all(c[0] == "q" and c[3] == "" for c in got)  # the explanation is optional


def test_nothing_is_called_when_ai_is_off_and_unknown_things_are_404(
    authed: TestClient, fake: Fake
) -> None:
    add(authed)
    r = generate(authed)
    assert r.status_code == 409 and r.json()["detail"] == {"code": "not_enabled"}
    assert fake.requests == []
    setup_ai(authed, fake)
    assert generate(authed, category=999).status_code == 404
    assert authed.get("/api/study/999/batches").status_code == 404
    assert authed.get("/api/study/1/batches/5").status_code == 404
    r = authed.post("/api/study/cards/999/answer", json={"choice": [0]})
    assert r.status_code == 404
    assert (
        authed.post("/api/study/cards/1/answer", json={"choice": "x"}).status_code
        == 422
    )


def test_reset_keeps_the_cards(authed: TestClient, fake: Fake) -> None:
    setup_ai(authed, fake)
    fake.reply = json.dumps(CARDS)
    add(authed, "x")
    generate(authed)
    card = authed.get("/api/study/1/batches/0").json()[0]
    authed.post(
        f"/api/study/cards/{card['id']}/answer",
        json={"choice": [card["options"].index("Docker")]},
    )
    assert authed.post("/api/study/1/reset").status_code == 204
    (b,) = authed.get("/api/study/1/batches").json()
    assert b == {"n": 0, "total": 1, "known": 0, "title": "T"}


def test_clearing_all_data_drops_the_cards(authed: TestClient, fake: Fake) -> None:
    setup_ai(authed, fake)
    fake.reply = json.dumps(CARDS)
    add(authed, "x")
    generate(authed)
    assert authed.get("/api/study").json()[0]["total"] == 1
    assert authed.delete("/api/data").status_code == 204
    assert authed.get("/api/study").json()[0]["total"] == 0


TRANSLATED = {
    "question": "What runs containers?",
    "options": ["Docker", "Excel", "Word"],
    "explanation": "Docker runs them.",
}


def one_card(authed: TestClient, fake: Fake) -> dict[str, Any]:
    setup_ai(authed, fake)
    fake.reply = json.dumps(
        [
            {
                "question": "Co uruchamia kontenery?",
                "options": ["Docker", "Excel", "Word"],
                "correct": [0],
                "explanation": "Docker je uruchamia.",
            }
        ]
    )
    add(authed, "x")
    generate(authed)
    fake.requests.clear()
    card: dict[str, Any] = authed.get("/api/study/1/batches/0").json()[0]
    return card


def translate(
    c: TestClient, card: dict[str, Any], to: str = "en", explanation: bool = False
) -> Any:
    return c.post(
        f"/api/study/cards/{card['id']}/translate",
        params={"to": to, "explanation": explanation},
    )


def test_a_question_is_translated_with_its_options_in_the_same_order(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    n = len(card["options"])
    fake.reply = json.dumps(
        {"question": "What?", "options": [f"o{i}" for i in range(n)]}
    )
    r = translate(authed, card)
    assert r.status_code == 200
    assert r.json() == {
        "question": "What?",
        "options": [f"o{i}" for i in range(n)],
        "explanation": "",
    }
    (req,) = fake.requests
    system, user = (m["content"] for m in req["body"]["messages"])
    assert "from Polish into English" in system
    sent = json.loads(user)
    assert (
        sent["question"] == "Co uruchamia kontenery?"
        and sent["options"] == card["options"]
    )
    assert (
        "explanation" not in sent
    )  # not before the answer: it would give the answer away


def test_the_explanation_is_translated_only_when_asked_for(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    n = len(card["options"])
    fake.reply = json.dumps({**TRANSLATED, "options": [f"o{i}" for i in range(n)]})
    r = translate(authed, card, explanation=True)
    assert r.json()["explanation"] == "Docker runs them."
    assert json.loads(fake.requests[-1]["body"]["messages"][1]["content"])[
        "explanation"
    ]
    assert (
        translate(authed, card).json()["explanation"] == ""
    )  # a reply with one is ignored


def test_a_translation_that_changes_the_options_is_refused(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    n = len(card["options"])
    for bad in (
        {"question": "q", "options": ["only one"]},  # a different number
        {"question": "", "options": ["a"] * n},
        {"question": "q", "options": ["a", 1, "c"][:n]},
        {"options": ["a"] * n},
        ["not", "an", "object"],
    ):
        fake.reply = json.dumps(bad)
        assert translate(authed, card).status_code == 502, bad
    fake.reply = "Sorry."
    assert translate(authed, card).status_code == 502


def test_translating_a_question_needs_ai_a_card_and_a_language(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    assert translate(authed, card, to="de").status_code == 422
    assert (
        authed.post("/api/study/cards/999/translate", params={"to": "en"}).status_code
        == 404
    )
    authed.put("/api/settings", json={"ai_enabled": False})
    fake.requests.clear()
    r = translate(authed, card)
    assert r.status_code == 409 and r.json()["detail"] == {"code": "not_enabled"}
    assert fake.requests == []


def stop(c: TestClient, run: str) -> Any:
    return c.post("/api/study/stop", params={"run": run})


def run_of(c: TestClient, run: str) -> Any:
    return c.post("/api/study/generate", params={"category": 1, "run": run})


def test_a_stopped_run_writes_nothing_and_asks_the_model_nothing(
    authed: TestClient, fake: Fake
) -> None:
    setup_ai(authed, fake)
    fake.reply = json.dumps(CARDS)
    add(authed, "a")
    add(authed, "b")
    assert stop(authed, "run-1").status_code == 204
    assert stop(authed, "run-1").status_code == 204  # idempotent
    fake.requests.clear()
    r = run_of(authed, "run-1")
    assert r.json() == {"added": 0, "failed": 0, "stopped": True}
    assert fake.requests == []  # not one model call
    assert authed.get("/api/study").json()[0]["total"] == 0


def test_a_stop_does_not_reach_another_run_or_a_plain_request(
    authed: TestClient, fake: Fake
) -> None:
    setup_ai(authed, fake)
    fake.reply = json.dumps(CARDS)
    add(authed, "a")
    stop(authed, "old-run")
    r = run_of(authed, "new-run")
    assert r.json() == {"added": 1, "failed": 0, "stopped": False}
    stop(authed, "other")
    assert (
        generate(authed, regenerate=True).json()["stopped"] is False
    )  # no run id: never stopped


def test_a_run_stopped_half_way_keeps_what_was_written_and_leaves_the_rest(
    authed: TestClient, fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    from compass.routes import study as routes

    setup_ai(authed, fake)
    for title in ("a", "b", "c"):
        add(authed, title)
    asked: list[str] = []

    def flashcards(title: str, body: str, s: dict[str, object]) -> list[ai.Card]:
        asked.append(title)
        if len(asked) == 1:
            routes.stop(
                "half"
            )  # the user presses Stop while the first note is being written
        return [("Q?", ["yes", "no"], [0], "")]

    real = ai.flashcards
    monkeypatch.setattr(ai, "flashcards", flashcards)
    r = run_of(authed, "half")
    assert r.json() == {"added": 1, "failed": 0, "stopped": True}
    assert len(asked) == 1  # the note in flight was finished, the others were not asked
    progress = authed.get("/api/study").json()[0]
    assert (
        progress["total"] == 1 and progress["notes"] == 2
    )  # two notes still without questions
    monkeypatch.setattr(
        ai, "flashcards", real
    )  # (undo() would also drop the fixtures' patches)
    fake.reply = json.dumps(CARDS)
    again = generate(authed)  # a later run goes on with the rest
    assert (
        again.json()["added"] == 2 and authed.get("/api/study").json()[0]["total"] == 3
    )


def test_stop_needs_a_run_of_a_sane_length(authed: TestClient) -> None:
    assert authed.post("/api/study/stop").status_code == 422
    assert stop(authed, "").status_code == 422
    assert stop(authed, "x" * 65).status_code == 422
