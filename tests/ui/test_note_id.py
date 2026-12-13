from compass.settings import SPEC
from compass.ui.page import INDEX_HTML
from compass.ui.settings_page import SETTINGS_HTML


def test_the_note_id_is_on_by_default_and_shown_on_notes_and_trash() -> None:
    assert SPEC["show_note_id"].default is True
    assert 'id="ctl-note-id"' in SETTINGS_HTML
    start = INDEX_HTML.index("function heroEyebrow(note)")
    assert (
        'SETTINGS.show_note_id ? h("span", {class: "nid"}, "#" + note.id)'
        in INDEX_HTML[start : start + 500]
    )
    assert (
        INDEX_HTML.count("heroEyebrow(note)") == 3
    )  # the definition, the note and the Trash
