import re

import pytest
from fastapi.testclient import TestClient

from compass.ui.i18n import STRINGS
from compass.ui.study_page import render_study


def test_the_page_needs_login(anon: TestClient) -> None:
    r = anon.get("/study")
    assert r.status_code == 303 and r.headers["location"] == "/login"


@pytest.mark.parametrize("lang", ["pl", "en"])
def test_it_renders_in_the_chosen_language(authed: TestClient, lang: str) -> None:
    authed.cookies.set("lang", lang)
    page = authed.get("/study").text
    assert f'<html lang="{lang}"' in page
    assert (
        STRINGS[lang]["study_title"] in page
        and STRINGS[lang]["study_confirm_title"] in page
    )
    assert not re.search(r"\[\[\w+\]\]", page) and "/*" not in page.split("<script>")[0]
    assert page.count("</script>") == 1


def test_it_makes_no_external_request_and_has_no_innerhtml() -> None:
    page = render_study("en")
    assert 'rel="icon"' in page and "innerHTML" not in page
    assert "https://" not in page
    assert "http://" not in page.replace("http://www.w3.org/2000/svg", "")


def test_the_ai_state_is_injected() -> None:
    ready = {
        "ai_enabled": True,
        "ai_connection": "local",
        "ai_address": "localhost:11434/v1",
        "ai_model_local": "m1",
    }
    assert "const AI_READY = false;" in render_study("en")
    assert "const AI_READY = true;" in render_study("en", ready)
    assert 'class="aitag" data-ai hidden' in render_study("en")


def test_the_notes_page_links_to_study_for_ai_only(authed: TestClient) -> None:
    page = authed.get("/").text
    assert 'href="/study" data-ai hidden' in page


def test_every_study_error_code_has_a_message_in_both_languages() -> None:
    page = render_study("en")
    codes = re.search(r"STUDY_ERRORS = \{(.*?)\};", page, re.DOTALL)
    assert codes
    for key in re.findall(r'"(\w+)"', codes.group(1)):
        assert all(key in STRINGS[lang] for lang in STRINGS), key


def test_the_study_page_has_the_app_sidebar(authed: TestClient) -> None:
    """The same shell as the notes page: logo, name, Settings, the shortcuts button and Log out stay."""
    page = authed.get("/study").text
    notes_page = authed.get("/").text
    for marker in (
        'class="app" id="app"',
        '<aside id="side">',
        '<div class="logo">',
        ">Compass ",
        'href="/settings"',
        'id="kbbtn"',
        'action="/logout"',
        'id="menu"',
        'id="scrim"',
    ):
        assert marker in page, marker
        assert marker in notes_page, marker
    # one copy of the shell rules, shared by both pages
    rule = "\naside {\n    scrollbar-width: thin;"
    assert page.count(rule) == notes_page.count(rule) == 1
    assert "wireShell()" in page and "wireShell()" in notes_page


def test_study_mode_can_be_switched_off(authed: TestClient) -> None:
    assert authed.get("/study").status_code == 200  # on by default
    authed.put("/api/settings", json={"study_mode": False})
    r = authed.get("/study", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    authed.put("/api/settings", json={"study_mode": True})
    assert authed.get("/study").status_code == 200


def test_the_sidebar_link_looks_like_the_ask_button_and_goes_when_study_mode_is_off(
    authed: TestClient,
) -> None:
    page = authed.get("/").text
    before, after = page.split('id="studylink"')
    link = before.rsplit("<a ", 1)[1] + after.split("</a>")[0]
    assert "askbtn" in link and "aibtn" in link  # the gradient frame
    assert 'class="aitag"' in link  # and the AI badge
    assert 'if (!SETTINGS.study_mode) $("#studylink").remove();' in page
    assert '"study_mode": true' in page  # on by default, embedded for the script


def test_the_study_settings_are_their_own_ai_section(authed: TestClient) -> None:
    from compass.ui.settings_page import render_settings

    page = render_settings("en")
    assert '<section class="ssec" id="study" data-ai hidden>' in page
    study = page.split('id="study"')[1].split("</section>")[0]
    assert STRINGS["en"]["study_title"] in study
    assert 'id="ctl-study"' in study and 'id="ctl-study-batch"' in study
    appearance = page.split('id="appearance"')[1].split("</section>")[0]
    assert "ctl-study" not in appearance  # not among the appearance settings


def test_a_question_can_be_translated_from_the_card() -> None:
    page = render_study("en")
    assert "/translate?to=" in page and "translateStrip(" in page
    assert 'icon("languages"' in page and "translateLabel(" in page


def test_generating_can_be_stopped_from_the_page() -> None:
    page = render_study("en")
    assert 'tr("study_stop")' in page and "/api/study/stop?run=" in page
    assert "AbortController" in page and "signal: ctrl.signal" in page


def test_the_page_carries_the_note_reader_and_the_drawer() -> None:
    page = render_study("en")
    assert "function mdBlocks" in page and "function readerBody" in page
    assert (
        "function hlNodes" in page
    )  # the reader's highlighter, shared with the notes page
    assert 'id="stdrawer"' in page and STRINGS["en"]["study_drawer_close"] in page
