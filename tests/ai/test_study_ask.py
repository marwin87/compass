# ruff: noqa: F811  (the `fake` fixture is imported from test_translate)
from typing import Any

from fastapi.testclient import TestClient

from compass.notes import study
from tests.ai.test_flashcards import one_card
from tests.ai.test_translate import (
    Fake,
    fake,  # noqa: F401  (the fixture, for pytest)
)

LONG = "x" * 3001


def ask(c: TestClient, card: dict[str, Any], question: str, **extra: Any) -> Any:
    return c.post(
        f"/api/study/cards/{card['id']}/ask", json={"question": question, **extra}
    )


def test_the_model_gets_the_note_the_question_the_right_answers_and_the_history(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    fake.reply = "Bo Docker je uruchamia."
    history = [
        {"role": "user", "text": "Co to Docker?"},
        {"role": "assistant", "text": "Narzędzie."},
    ]
    r = ask(authed, card, "Dlaczego A?", history=history)
    assert r.status_code == 200 and r.json() == {"answer": "Bo Docker je uruchamia."}
    (req,) = fake.requests
    system, user = (m["content"] for m in req["body"]["messages"])
    assert "language of the student's new message" in system
    assert "# T\n\nx" in user  # the note
    assert "Co uruchamia kontenery?" in user and "Docker je uruchamia." in user
    assert "Docker (right)" in user and "Excel (right)" not in user
    assert "Student: Co to Docker?\nHelper: Narzędzie." in user
    assert user.endswith("Student's new message: Dlaczego A?")


def test_nothing_is_saved_and_the_progress_is_untouched(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    fake.reply = "ok"
    ask(authed, card, "Czemu?")
    assert authed.get("/api/study/1/batches").json()[0]["known"] == 0


def test_the_input_is_limited(authed: TestClient, fake: Fake) -> None:
    card = one_card(authed, fake)
    turn = {"role": "user", "text": "a"}
    assert ask(authed, card, "").status_code == 422
    assert ask(authed, card, "q" * 501).status_code == 422
    assert ask(authed, card, "q", history=[turn] * 7).status_code == 422
    assert ask(authed, card, "q", history=[{**turn, "text": LONG}]).status_code == 422
    assert (
        ask(authed, card, "q", history=[{"role": "system", "text": "a"}]).status_code
        == 422
    )
    assert fake.requests == []


def test_an_unknown_card_a_trashed_note_and_a_model_that_is_off(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    assert (
        authed.post("/api/study/cards/999/ask", json={"question": "q"}).status_code
        == 404
    )
    fake.reply = "ok"
    authed.put("/api/settings", json={"ai_enabled": False})
    r = ask(authed, card, "q")
    assert r.status_code == 409 and r.json()["detail"] == {"code": "not_enabled"}
    authed.put("/api/settings", json={"ai_enabled": True})
    authed.delete("/api/notes/1")
    assert ask(authed, card, "q").status_code == 404
    assert fake.requests == []


def test_a_failing_model_is_a_502_without_the_note_in_the_message(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    fake.status = 500
    r = ask(authed, card, "q")
    assert r.status_code == 502 and r.json()["detail"] == {"code": "failed"}
    assert "Docker" not in r.text


def test_a_hint_never_sends_the_right_answers_or_the_explanation(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    fake.reply = "Zastanów się nad cyklem życia."
    r = ask(authed, card, "Naprowadź mnie", hint=True)
    assert r.status_code == 200 and r.json() == {
        "answer": "Zastanów się nad cyklem życia."
    }
    (req,) = fake.requests
    system, user = (m["content"] for m in req["body"]["messages"])
    assert "Give a hint, not the answer" in system
    assert "(right)" not in user and "Docker je uruchamia." not in user
    assert "Explanation:" not in user
    for option in card["options"]:  # the options themselves are the question
        assert option in user
    ctx = study.ask_context(card["id"], hint=True)
    assert ctx and ctx.correct == [] and ctx.explanation == ""
    full = study.ask_context(card["id"])
    assert full and full.correct and full.explanation == "Docker je uruchamia."


def test_without_the_hint_flag_the_full_prompt_is_used(
    authed: TestClient, fake: Fake
) -> None:
    card = one_card(authed, fake)
    fake.reply = "ok"
    ask(authed, card, "q", hint=False)
    system, user = (m["content"] for m in fake.requests[0]["body"]["messages"])
    assert "Give a hint" not in system and "(right)" in user and "Explanation:" in user
