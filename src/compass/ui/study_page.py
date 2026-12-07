"""The study page (served at `/study`): flashcards from the notes, by category, in batches.

Same rules as the other pages (see docs/STYLE_GUIDE.md section 13): DOM calls only, no external
requests, every string in both languages. The counting and batching are the server's (`/api/study`);
the page only draws them and walks through the cards.
"""

from collections.abc import Mapping

from compass.ui import asset, core
from compass.ui.page import COMMON_CSS, FAVICON_LINK, SHELL_CSS, fill

STUDY_CSS = asset("study.css")
STUDY_JS = asset("study.js")

STUDY_HTML = (
    asset("study.html")
    .replace("<!--FAVICON-->", FAVICON_LINK)
    .replace("/*CSS*/", COMMON_CSS + SHELL_CSS + STUDY_CSS)
    .replace("/*CORE*/", core.CORE_JS)
    .replace("/*STUDY_JS*/", STUDY_JS)
)


def render_study(lang: str, settings: Mapping[str, object] | None = None) -> str:
    return core.inject(fill(STUDY_HTML, lang), lang, settings)
