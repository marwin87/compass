import json
import re
from collections.abc import Iterator
from typing import Any

import httpx2 as httpx
import pytest
from playwright.sync_api import Page, expect

from tests.ai.test_translate import Fake
from tests.e2e.pages import T, open_settings, unique

QUESTIONS = 8


def question(i: int, right: list[int] | None = None) -> dict[str, Any]:
    return {
        "question": f"Pytanie {i}?",
        "options": [f"Dobra {i}", f"Zła {i}", f"Inna {i}"],
        "correct": right or [0],
        "explanation": f"Wyjaśnienie {i}",
    }


def start_model(api: httpx.Client, fake: Fake) -> None:
    settings = {
        "ai_enabled": True,
        "ai_connection": "local",
        "ai_address": fake.url,
        "ai_model_local": "m1",
    }
    assert api.put("/api/settings", json=settings).status_code == 200


@pytest.fixture
def model(api: httpx.Client) -> Iterator[Fake]:
    """AI switched on against a fake model that writes QUESTIONS questions for every note."""
    fake = Fake()
    fake.reply = json.dumps([question(i) for i in range(QUESTIONS)])
    start_model(api, fake)
    try:
        yield fake
    finally:
        fake.server.shutdown()  # the autouse `clean` fixture switches AI off again


def known(n: int, total: int = QUESTIONS) -> str:
    return str(T["study_cards_count"]).format(known=n, total=total)


def add_note(api: httpx.Client, title: str, body: str = "treść") -> Any:
    return api.post("/api/notes", json={"title": title, "body": body, "tags": []})


def test_generate_answer_a_batch_and_reset(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    title = unique("nauka")
    add_note(api, title)
    app.goto("/study")

    app.get_by_role("button", name=T["study_generate"]).click()
    expect(app.get_by_text(known(0))).to_be_visible()
    assert len(model.requests) == 1

    app.get_by_role("button", name=T["study_open"]).click()
    expect(app.get_by_text(T["study_batch"].format(n=1))).to_be_visible()
    expect(app.get_by_text(title, exact=True)).to_be_visible()  # the batch is titled
    app.get_by_role("button", name=T["study_batch_start"]).click()
    for i in range(QUESTIONS):
        expect(app.get_by_text(f"Pytanie {i}?")).to_be_visible()
        expect(app.get_by_text(f"Wyjaśnienie {i}")).to_have_count(
            0
        )  # not before answering
        expect(app.get_by_role("radio")).to_have_count(3)  # one right answer: radio
        expect(app.get_by_role("button", name=T["study_check"])).to_be_disabled()
        app.get_by_label(f"Dobra {i}").check()
        app.get_by_role("button", name=T["study_check"]).click()
        expect(app.get_by_text(T["study_right"])).to_be_visible()
        expect(app.get_by_text(f"Wyjaśnienie {i}")).to_be_visible()
        last = i == QUESTIONS - 1
        app.get_by_role(
            "button", name=T["study_finish" if last else "study_continue"]
        ).click()
    summary = T["study_summary"].format(known=QUESTIONS, total=QUESTIONS)
    expect(app.get_by_text(summary)).to_be_visible()

    app.get_by_role("button", name=T["study_to_batches"]).click()
    expect(app.get_by_text(T["study_batch_done"])).to_be_visible()
    app.reload()  # the progress is on the server
    app.get_by_role(
        "button", name=T["study_batch_again"]
    ).click()  # all known: "Once more"
    expect(app.get_by_text(T["study_batch_done"])).to_be_visible()

    app.get_by_role("button", name=T["study_more"]).click()  # the batch's menu
    app.get_by_role("button", name=T["study_reset"]).click()
    app.get_by_role("button", name=T["cancel"]).click()  # a reset asks first
    expect(app.get_by_text(T["study_batch_done"])).to_be_visible()
    app.get_by_role("button", name=T["study_more"]).click()
    app.get_by_role("button", name=T["study_reset"]).click()
    app.get_by_role("button", name=T["study_confirm_yes"]).click()
    expect(app.get_by_text(T["study_batch_done"])).to_have_count(0)
    expect(app.get_by_text(known(0))).to_be_visible()


def test_checkboxes_for_several_right_answers_and_a_repeat_of_mistakes(
    app: Page, api: httpx.Client
) -> None:
    fake = Fake()
    fake.reply = json.dumps([question(0, right=[0, 1]), question(1)])
    start_model(api, fake)
    try:
        add_note(api, unique("nauka"))
        app.goto("/study")
        app.get_by_role("button", name=T["study_generate"]).click()
        app.get_by_role("button", name=T["study_open"]).click()
        app.get_by_role("button", name=T["study_batch_start"]).click()

        expect(app.get_by_role("checkbox")).to_have_count(
            3
        )  # several right: checkboxes
        expect(app.get_by_text(T["study_pick_many"])).to_be_visible()
        app.get_by_label("Dobra 0").check()  # only one of the two right ones
        app.get_by_role("button", name=T["study_check"]).click()
        expect(app.get_by_text(T["study_wrong"])).to_be_visible()
        expect(app.get_by_role("checkbox", name="Dobra 0")).to_be_disabled()
        app.get_by_role("button", name=T["study_continue"]).click()

        expect(app.get_by_role("radio")).to_have_count(3)
        app.get_by_label("Dobra 1").check()
        app.get_by_role("button", name=T["study_check"]).click()
        app.get_by_role("button", name=T["study_finish"]).click()
        expect(
            app.get_by_text(T["study_summary"].format(known=1, total=2))
        ).to_be_visible()

        rows = app.get_by_role("listitem")  # the review: one line a question
        expect(rows).to_have_count(2)
        expect(rows.nth(0)).to_contain_text(
            T["study_yours"] + ": Dobra 0"
        )  # what was ticked
        expect(rows.nth(0)).to_contain_text(T["study_correct_was"] + ": ")
        expect(rows.nth(1)).to_contain_text("Dobra 1")  # a right one names its answer

        app.get_by_role("button", name=T["study_repeat"]).click()  # only the mistake
        expect(
            app.get_by_text("1 / 1", exact=True)
        ).to_be_visible()  # a run of the one mistake
        app.get_by_label("Dobra 0").check()
        app.get_by_label("Zła 0").check()
        app.get_by_role("button", name=T["study_check"]).click()
        expect(app.get_by_text(T["study_right"])).to_be_visible()
        app.get_by_role("button", name=T["study_finish"]).click()
        expect(
            app.get_by_text(T["study_summary"].format(known=2, total=2))
        ).to_be_visible()
    finally:
        fake.server.shutdown()


def test_regenerating_asks_first_and_writes_the_questions_again(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    expect(app.get_by_role("button", name=T["study_open"])).to_be_visible()
    assert len(model.requests) == 1

    app.get_by_role("button", name=T["study_generate"]).click()  # nothing new
    expect(app.get_by_text(T["study_nothing"])).to_be_visible()
    assert len(model.requests) == 1

    app.get_by_role("button", name=T["study_regen_all"]).click()
    app.get_by_role("button", name=T["cancel"]).click()
    assert len(model.requests) == 1
    app.get_by_role("button", name=T["study_regen_all"]).click()
    app.get_by_role("button", name=T["study_confirm_yes"]).click()
    expect(app.get_by_text(re.compile(r"Nowe pytania: 8"))).to_be_visible()
    assert len(model.requests) == 2


def test_buttons_are_disabled_while_generating(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    model.delay = 1.0  # long enough to look at the page while the model works
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    for key in ("study_generate", "study_regen_all"):
        expect(app.get_by_role("button", name=T[key], exact=True)).to_be_disabled()
    expect(app.get_by_role("button", name=T["study_open"])).to_be_visible()  # done
    expect(app.get_by_role("button", name=T["study_regen_all"])).to_be_enabled()


def test_the_page_says_whether_the_questions_are_up_to_date(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    title = unique("nauka")
    note = add_note(api, title)
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    expect(app.get_by_text(T["study_state_ok"])).to_be_visible()
    expect(app.get_by_text(T["study_fresh"], exact=True)).to_be_visible()

    add_note(api, unique("nowa"), "inna")
    app.reload()  # a new note: it has no questions yet
    expect(app.get_by_text(T["study_state_missing"].format(count=1))).to_be_visible()
    expect(app.get_by_text(T["study_outdated"], exact=True)).to_be_visible()
    app.get_by_role("button", name=T["study_generate"]).click()
    expect(app.get_by_text(T["study_state_ok"])).to_be_visible()

    edited = {"title": title, "body": "zmieniona treść", "tags": []}
    assert api.put(f"/api/notes/{note.json()['id']}", json=edited).status_code == 200
    app.reload()  # an edited note: its questions describe the old text
    expect(app.get_by_text(T["study_state_stale"].format(count=1))).to_be_visible()
    expect(app.get_by_text(T["study_outdated"], exact=True)).to_be_visible()
    app.get_by_role(
        "button", name=T["study_more"]
    ).click()  # the rare actions are in a menu
    app.get_by_role("button", name=T["study_regen_cat"], exact=True).click()
    app.get_by_role("button", name=T["study_confirm_yes"]).click()
    expect(app.get_by_text(T["study_state_ok"])).to_be_visible()


def test_the_app_menu_stays_and_its_middle_part_follows_study_mode(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    app.goto("/study")
    side = app.get_by_role("complementary")
    expect(side.get_by_text("Compass")).to_be_visible()
    expect(side.get_by_role("link", name=T["settings_title"])).to_be_visible()
    expect(side.get_by_role("button", name=T["logout"])).to_be_visible()
    side.get_by_role("button", name=T["sc_help"]).click()  # the shortcuts window
    expect(app.get_by_role("dialog")).to_be_visible()
    app.keyboard.press("Escape")
    expect(app.get_by_role("dialog")).to_have_count(0)

    app.get_by_role("button", name=T["study_generate"]).click()
    category = side.get_by_role("button", name="0/8")
    expect(category).to_be_visible()  # a category with questions, with its progress
    category.click()
    expect(app.get_by_text(T["study_batch"].format(n=1))).to_be_visible()
    side.get_by_role("button", name=T["study_overview"]).click()
    expect(app.get_by_role("button", name=T["study_open"])).to_be_visible()

    app.get_by_role("button", name=T["study_open"]).click()
    app.get_by_role("button", name=T["study_batch_start"]).click()
    app.get_by_label("Dobra 0").check()
    app.get_by_role("button", name=T["study_check"]).click()
    expect(
        side.get_by_role("button", name="1/8")
    ).to_be_visible()  # follows the answers


def test_study_mode_switch_hides_the_link_and_the_page(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    app.goto("/")
    link = app.get_by_role("link", name=T["study_title"])
    expect(link).to_be_visible()  # on by default
    expect(
        link.get_by_text("AI", exact=True)
    ).to_be_visible()  # with the AI badge, like Ask

    open_settings(app, "appearance")
    switch = app.locator("#ctl-study")
    expect(switch.get_by_role("button", name=T["ai_on"])).to_have_attribute(
        "aria-pressed", "true"
    )
    switch.get_by_role("button", name=T["ai_off"]).click()
    expect(app.locator("#toast")).to_have_text(T["settings_saved"])

    app.goto("/")
    expect(app.get_by_role("link", name=T["study_title"])).to_have_count(0)
    app.goto("/study")
    expect(app).to_have_url(re.compile(r"/$"))  # the page does not open either

    assert api.put("/api/settings", json={"study_mode": True}).status_code == 200
    app.goto("/")
    expect(app.get_by_role("link", name=T["study_title"])).to_be_visible()


def test_the_study_mode_switch_is_there_only_with_ai(app: Page) -> None:
    open_settings(app, "appearance")  # AI is off here
    expect(app.locator("#ctl-study")).to_be_hidden()


def test_a_question_is_translated_and_the_explanation_comes_with_the_answer(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    app.get_by_role("button", name=T["study_open"]).click()
    app.get_by_role("button", name=T["study_batch_start"]).click()
    expect(app.get_by_text("Pytanie 0?")).to_be_visible()
    app.get_by_label("Dobra 0").check()  # ticked before translating: the tick stays

    model.reply = json.dumps(
        {"question": "Question 0?", "options": ["T-a", "T-b", "T-c"]}
    )
    translate = app.get_by_role("button", name=T["translate_pl_en"])
    translate.click()
    expect(app.get_by_text("Question 0?")).to_be_visible()
    expect(app.get_by_label("T-a")).to_be_visible()
    expect(app.get_by_role("radio", checked=True)).to_have_count(1)

    model.reply = json.dumps(
        {
            "question": "Question 0?",
            "options": ["T-a", "T-b", "T-c"],
            "explanation": "Explained in English",
        }
    )
    app.get_by_role("button", name=T["study_check"]).click()
    expect(app.get_by_text(T["study_right"])).to_be_visible()
    expect(
        app.get_by_text("Explained in English")
    ).to_be_visible()  # asked for after the answer
    asked = [
        json.loads(r["body"]["messages"][1]["content"])
        for r in model.requests
        if "Translate" in r["body"]["messages"][0]["content"]
    ]
    assert "explanation" not in asked[0] and "explanation" in asked[1]

    translate.click()  # back to the original
    expect(app.get_by_text("Pytanie 0?")).to_be_visible()
    expect(app.get_by_text("Wyjaśnienie 0")).to_be_visible()
    expect(app.get_by_text("Question 0?")).to_have_count(0)


def test_a_failed_translation_says_so_and_can_be_tried_again(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    app.get_by_role("button", name=T["study_open"]).click()
    app.get_by_role("button", name=T["study_batch_start"]).click()
    model.reply = "Sorry, I cannot."
    app.get_by_role("button", name=T["translate_pl_en"]).click()
    expect(app.get_by_text(T["ai_err_failed"])).to_be_visible()
    expect(
        app.get_by_text("Pytanie 0?")
    ).to_be_visible()  # the question can still be answered
    model.reply = json.dumps({"question": "Question 0?", "options": ["a", "b", "c"]})
    app.get_by_role("button", name=T["retry"]).click()
    expect(app.get_by_text("Question 0?")).to_be_visible()


def test_questions_can_be_skipped_and_revisited_and_a_skipped_one_is_not_known(
    app: Page, api: httpx.Client
) -> None:
    fake = Fake()
    fake.reply = json.dumps([question(0), question(1), question(2)])
    start_model(api, fake)
    try:
        add_note(api, unique("nauka"))
        app.goto("/study")
        app.get_by_role("button", name=T["study_generate"]).click()
        app.get_by_role("button", name=T["study_open"]).click()
        app.get_by_role("button", name=T["study_batch_start"]).click()

        prev = app.get_by_role("button", name=T["study_prev"])
        expect(prev).to_be_disabled()  # nothing before the first
        app.get_by_role("button", name=T["study_skip"]).click()  # question 0 skipped
        expect(app.get_by_text("Pytanie 1?")).to_be_visible()
        app.get_by_label("Dobra 1").check()
        app.get_by_role("button", name=T["study_check"]).click()
        expect(app.get_by_text(T["study_right"])).to_be_visible()
        prev.click()  # back to the skipped one: still open
        expect(app.get_by_text("Pytanie 0?")).to_be_visible()
        expect(app.get_by_role("radio", checked=True)).to_have_count(0)
        app.get_by_role("button", name=T["study_skip"]).click()
        expect(
            app.get_by_text(T["study_right"])
        ).to_be_visible()  # question 1 keeps its result
        app.get_by_role("button", name=T["study_continue"]).click()
        app.get_by_role("button", name=T["study_finish"]).click()  # question 2 skipped

        summary = T["study_summary"].format(known=1, total=3)
        expect(app.get_by_text(summary)).to_be_visible()  # only the answered one counts
        expect(app.get_by_role("listitem")).to_have_count(3)
        expect(app.get_by_text(T["study_skipped"], exact=True)).to_have_count(2)
        app.get_by_role("button", name=T["study_repeat"]).click()
        expect(
            app.get_by_text("Pytanie 0?")
        ).to_be_visible()  # the repeat has the two skipped
    finally:
        fake.server.shutdown()


def test_a_backup_brings_the_questions_and_the_progress_back(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    app.get_by_role("button", name=T["study_open"]).click()
    app.get_by_role("button", name=T["study_batch_start"]).click()
    app.get_by_label("Dobra 0").check()
    app.get_by_role("button", name=T["study_check"]).click()
    expect(app.get_by_text(T["study_right"])).to_be_visible()

    backup = api.get("/api/export").text
    assert '"study"' in backup  # the questions are in the file
    assert api.delete("/api/data").status_code == 204
    assert api.post("/api/import", content=backup).status_code == 200

    app.goto("/study")
    app.get_by_role("button", name=T["study_open"]).click()
    expect(
        app.get_by_text(known(1))
    ).to_be_visible()  # 8 questions, one known: no new generating
    assert len(model.requests) == 1


def press_for(app: Page, label: str, digit: bool = False) -> None:
    """Press the key of the option with this label (the server shuffles the options)."""
    app.get_by_role("radio").first.wait_for()  # `all()` does not wait
    names = [
        r.get_attribute("aria-label") or r.evaluate("e => e.labels[0].textContent")
        for r in app.get_by_role("radio").all()
    ]
    at = next(k for k, text in enumerate(names) if label in text)
    app.keyboard.press(str(at + 1) if digit else "abcd"[at])


def test_the_keyboard_picks_checks_and_goes_on(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    app.get_by_role("button", name=T["study_open"]).click()
    app.get_by_role("button", name=T["study_batch_start"]).click()

    press_for(app, "Dobra 0")  # a letter picks the option in that place
    expect(app.get_by_role("radio", name="Dobra 0")).to_be_checked()
    app.keyboard.press("Enter")  # checks
    expect(app.get_by_text(T["study_right"])).to_be_visible()
    app.keyboard.press("Enter")  # goes on
    expect(app.get_by_text("Pytanie 1?")).to_be_visible()

    press_for(app, "Zła 1", digit=True)  # digits work too: a wrong one this time
    expect(app.get_by_role("radio", name="Zła 1")).to_be_checked()
    app.keyboard.press("Enter")
    expect(app.get_by_text(T["study_wrong"])).to_be_visible()
    press_for(app, "Inna 1")  # an answered question does not change
    expect(app.get_by_role("radio", name="Zła 1")).to_be_checked()


def test_continue_goes_to_the_next_unfinished_batch_and_the_bar_jumps(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    expect(app.get_by_text(T["study_resume"], exact=True)).to_be_visible()
    app.get_by_role("button", name=T["study_continue"]).click()  # the hero's button
    expect(app.get_by_text("Pytanie 0?")).to_be_visible()
    expect(app.get_by_text(f"1 / {QUESTIONS}", exact=True)).to_be_visible()

    segment = T["study_card_of"].format(n=3, total=QUESTIONS)
    app.get_by_role("button", name=segment).click()  # a click on the bar jumps there
    expect(app.get_by_text("Pytanie 2?")).to_be_visible()
    expect(app.get_by_role("button", name=segment)).to_have_attribute(
        "aria-current", "step"
    )


def test_a_category_without_questions_has_its_own_generate_button(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    other = api.post("/api/categories", json={"name": unique("inna")}).json()["id"]
    add_note(api, unique("nauka"))
    assert (
        api.post(
            "/api/notes",
            json={
                "title": unique("druga"),
                "body": "inna",
                "tags": [],
                "category_id": other,
            },
        ).status_code
        == 201
    )
    assert api.post("/api/study/generate", params={"category": 1}).status_code == 200
    app.goto("/study")
    own = app.get_by_role("button", name=T["study_gen_cat"])
    expect(own).to_have_count(1)  # only the category that has none
    own.click()
    expect(app.get_by_role("button", name=T["study_gen_cat"])).to_have_count(0)
    expect(app.get_by_role("button", name=T["study_open"])).to_have_count(2)


def test_generating_can_be_stopped_and_picked_up_again(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    model.delay = 1.0  # long enough to press Stop while the model works
    for i in range(3):
        add_note(api, unique(f"nauka{i}"), f"treść {i}")
    app.goto("/study")
    expect(app.get_by_text("null", exact=True)).to_have_count(
        0
    )  # no "Continue" yet: nothing is drawn for it
    app.get_by_role("button", name=T["study_generate"], exact=True).click()
    stop = app.get_by_role("button", name=T["study_stop"])
    expect(stop).to_be_enabled()  # the one button that stays alive
    expect(
        app.get_by_role("button", name=T["study_generate"], exact=True)
    ).to_be_disabled()
    stop.click()

    expect(
        app.get_by_text(T["study_stopped"])
    ).to_be_visible()  # the page is free at once
    expect(stop).to_have_count(0)
    expect(
        app.get_by_role("button", name=T["study_generate"], exact=True)
    ).to_be_enabled()
    total = api.get("/api/study").json()[0]["total"]
    assert total < 3 * QUESTIONS  # not every note was written

    model.delay = 0
    app.get_by_role("button", name=T["study_generate"], exact=True).click()
    expect(
        app.get_by_text(known(0, 3 * QUESTIONS))
    ).to_be_visible()  # the rest came later


def test_the_note_of_a_question_opens_beside_it_and_keeps_the_place(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    title, body = unique("szuflada"), unique("treść-źródła")
    add_note(api, title, body)
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    expect(app.get_by_text(known(0))).to_be_visible()
    app.get_by_role("button", name=T["study_open"]).click()
    app.get_by_role("button", name=T["study_batch_start"]).click()

    chip = T["study_note_chip"].format(title=title)
    expect(app.get_by_role("button", name=chip)).to_have_count(
        0
    )  # not before answering
    app.get_by_label("Dobra 0").check()
    app.get_by_role("button", name=T["study_check"]).click()
    app.get_by_role("button", name=chip).click()

    drawer = app.get_by_label(T["study_drawer_label"])
    expect(drawer.get_by_text(body)).to_be_visible()  # the note, rendered
    expect(app.get_by_text("Pytanie 0?")).to_be_visible()  # the question stays
    expect(app.get_by_text("Wyjaśnienie 0")).to_be_visible()

    app.keyboard.press("Escape")
    expect(drawer).to_be_hidden()
    expect(app.get_by_role("button", name=chip)).to_be_focused()
    expect(app.get_by_text("Pytanie 0?")).to_be_visible()


def test_the_ai_tab_answers_about_a_checked_question_and_starts_over_on_the_next(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("ai"), unique("treść"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    expect(app.get_by_text(known(0))).to_be_visible()
    app.get_by_role("button", name=T["study_open"]).click()
    app.get_by_role("button", name=T["study_batch_start"]).click()

    ask = app.get_by_role("button", name=T["study_ask_ai"])
    expect(ask).to_have_count(0)  # before checking there is only the hint button
    expect(app.get_by_role("button", name=T["study_hint_ai"])).to_be_visible()
    app.get_by_label("Dobra 0").check()
    app.get_by_role("button", name=T["study_check"]).click()
    model.reply = "Bo tak działa wolumen."
    ask.click()

    drawer = app.get_by_label(T["study_drawer_label"])
    expect(drawer.get_by_role("tab", name=T["study_ask_ai"])).to_have_attribute(
        "aria-selected", "true"
    )
    box = drawer.get_by_label(T["study_ask_ph"])
    box.fill("abc")  # letters typed here are not the question's keys
    expect(app.get_by_label("Dobra 0")).to_be_checked()
    box.fill("Dlaczego?")
    drawer.get_by_role("button", name=T["study_ask_send"]).click()
    expect(drawer.get_by_text("Bo tak działa wolumen.")).to_be_visible()
    expect(drawer.get_by_text("Dlaczego?")).to_be_visible()

    app.get_by_role("button", name=T["study_continue"]).click()
    expect(app.get_by_text("Pytanie 1?")).to_be_visible()
    expect(drawer.get_by_text("Bo tak działa wolumen.")).to_have_count(0)
    expect(
        drawer.get_by_text(T["study_ask_hint_note"])
    ).to_be_visible()  # a new question: hints again


def test_a_hint_before_checking_keeps_the_talk_and_adds_the_note_afterwards(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    title = unique("podpowiedź")
    add_note(api, title, unique("treść"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    expect(app.get_by_text(known(0))).to_be_visible()
    app.get_by_role("button", name=T["study_open"]).click()
    app.get_by_role("button", name=T["study_batch_start"]).click()

    model.reply = "Pomyśl o cyklu życia kontenera."
    model.requests.clear()
    app.get_by_role("button", name=T["study_hint_ai"]).click()
    drawer = app.get_by_label(T["study_drawer_label"])
    expect(drawer.get_by_text(T["study_ask_hint_note"])).to_be_visible()
    expect(drawer.get_by_role("tab", name=T["study_drawer_note"])).to_have_count(0)
    drawer.get_by_role("button", name=T["study_hint_sug_1"]).click()
    expect(drawer.get_by_text("Pomyśl o cyklu życia kontenera.")).to_be_visible()
    (req,) = model.requests
    system, user = (m["content"] for m in req["body"]["messages"])
    assert (
        "Give a hint" in system and "(right)" not in user and "Wyjaśnienie" not in user
    )

    app.get_by_label(
        "Dobra 0"
    ).check()  # the drawer stays open while the answer is checked
    app.get_by_role("button", name=T["study_check"]).click()
    expect(drawer.get_by_text("Pomyśl o cyklu życia kontenera.")).to_be_visible()
    expect(drawer.get_by_text(T["study_ask_hint_note"])).to_have_count(0)
    drawer.get_by_role("tab", name=T["study_drawer_note"]).click()
    expect(drawer.get_by_text(title)).to_be_visible()


def test_the_generate_buttons_use_the_ai_style(app: Page, model: Fake) -> None:
    app.goto("/study")
    box = app.locator("#genbox")
    expect(box.locator(".aibtn")).to_have_count(2)
    expect(box.locator(".aibtn.fill")).to_have_count(1)  # only Generate is emphasised
    expect(box.locator(".aibtn.fill")).to_have_text(T["study_generate"])
    expect(box.locator(".aitag")).to_have_count(1)  # one tag for the whole row


def test_a_batch_with_progress_goes_on_with_the_unanswered_questions(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    app.get_by_role("button", name=T["study_open"]).click()
    app.get_by_role("button", name=T["study_batch_start"]).click()
    for _ in range(3):  # three right answers, then leave the batch
        expect(app.get_by_text(f"/ {QUESTIONS}")).to_be_visible()
        number = app.get_by_text(re.compile(r"^Pytanie \d+\?$")).inner_text()[8:-1]
        app.get_by_label(f"Dobra {number}").check()  # the order is random
        app.get_by_role("button", name=T["study_check"]).click()
        app.get_by_role("button", name=T["study_continue"]).click()
    up = app.locator(".qbar").get_by_role("button", name=T["category_default"])
    up.click()  # the path above the question leads back to the batches
    expect(app.get_by_text(known(3))).to_be_visible()

    # the same button now says Continue and asks only the 5 that are left
    app.get_by_role("button", name=T["study_batch_continue"]).click()
    expect(app.get_by_text(f"1 / {QUESTIONS - 3}")).to_be_visible()

    # the menu still offers the whole batch
    app.locator(".qbar").get_by_role("button", name=T["category_default"]).click()
    app.get_by_role("button", name=T["study_more"]).click()
    app.get_by_role("button", name=T["study_batch_all"]).click()
    expect(app.get_by_text(f"1 / {QUESTIONS}")).to_be_visible()


def test_the_path_leads_up_one_level_at_a_time(
    app: Page, api: httpx.Client, model: Fake
) -> None:
    add_note(api, unique("nauka"))
    app.goto("/study")
    app.get_by_role("button", name=T["study_generate"]).click()
    app.get_by_role("button", name=T["study_open"]).click()
    path = app.get_by_role("navigation", name=T["study_path"])
    expect(path.get_by_role("heading", name=T["category_default"])).to_be_visible()

    app.get_by_role("button", name=T["study_batch_start"]).click()
    path = app.get_by_role("navigation", name=T["study_path"])
    expect(path.get_by_text(T["study_batch"].format(n=1))).to_be_visible()
    path.get_by_role("button", name=T["category_default"]).click()  # to the batches
    path = app.get_by_role("navigation", name=T["study_path"])
    path.get_by_role("button", name=T["study_overview"]).click()  # to the overview
    expect(app.get_by_role("button", name=T["study_open"])).to_be_visible()
