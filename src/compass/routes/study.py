import threading
from collections import deque
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from compass import ai, api, settings
from compass.notes import categories, study, summaries

router = APIRouter(prefix="/api/study")


class Generated(BaseModel):
    added: int  # cards written
    failed: int  # notes the model could not write cards for (they keep what they had)
    stopped: bool = False  # the user stopped the run: the notes after the current one were left alone


class Translated(BaseModel):
    question: str
    options: list[str]  # the same number, in the same order
    explanation: str  # empty unless it was asked for


class Choice(BaseModel):
    choice: list[int]  # indexes of the options the user ticked


# Runs the user stopped (the page names a run with an id of its own and sends it with every request of
# it), so a late or old "stop" cannot stop the next run. The last few are enough.
_stopped: deque[str] = deque(maxlen=20)
_lock = threading.Lock()


def _is_stopped(run: str) -> bool:
    with _lock:
        return bool(run) and run in _stopped


def _size() -> int:
    """Most cards in a batch: the `study_batch` setting."""
    return int(str(settings.current()["study_batch"]))


def _category(category_id: int) -> None:
    if all(c.id != category_id for c in categories.list_categories()):
        raise api.not_found("Category")


@router.get("")
def overview() -> list[study.Progress]:
    """Progress of every category (no model call)."""
    return study.overview([c.id for c in categories.list_categories()])


@router.post("/generate")
def generate(category: int, regenerate: bool = False, run: str = "") -> Generated:
    """Write questions for the notes of one category: only those with none yet, or (`regenerate`) every
    note again, which drops the progress of the notes the model answered for. A note the model fails
    on is counted and skipped, so one bad answer does not stop the rest (and it keeps its old cards).
    A plain `def` (threadpool), one category a call: the page loops over categories and shows the
    progress. ponytail: notes one after another; parallel calls if a category is too slow.
    A stopped `run` (see `stop`) ends the loop before the next note; a model call in flight cannot be
    cut, so the note it is for is still written. What was written stays.
    """
    _category(category)
    s = settings.current()
    try:
        ai.ready(s)
    except ai.AIError as problem:
        raise api.ai_error(problem) from None
    added = failed = 0
    for note_id, title, body in study.sources(category, every=regenerate):
        if _is_stopped(run):
            return Generated(added=added, failed=failed, stopped=True)
        try:
            pairs = ai.flashcards(title, body, s)
        except ai.AIError:
            failed += 1
            continue
        if pairs and study.replace_for_note(
            note_id, pairs, summaries.digest(title, body)
        ):
            added += len(pairs)
    return Generated(added=added, failed=failed)


@router.post("/stop", status_code=204)
def stop(run: str) -> None:
    """Stop a generating run after the note being written (idempotent; an unknown run is just remembered)."""
    if not 1 <= len(run) <= 64:
        raise HTTPException(status_code=422, detail={"code": "invalid_run"})
    with _lock:
        if run not in _stopped:
            _stopped.append(run)


@router.get("/{category}/batches")
def batches(category: int) -> list[study.Batch]:
    _category(category)
    return study.batches(category, _size())


@router.get("/{category}/batches/{n}")
def batch(category: int, n: int) -> list[study.Card]:
    _category(category)
    cards = study.cards(category, n, _size())
    if not cards:
        raise api.not_found("Batch")
    return cards


@router.post("/cards/{card_id}/answer")
def answer(card_id: int, body: Choice) -> study.Result:
    """Grade an answer; the result is kept as the card's progress."""
    result = study.answer(card_id, body.choice)
    if result is None:
        raise api.not_found("Card")
    return result


@router.post("/cards/{card_id}/translate")
def translate(
    card_id: int, to: Literal["en", "pl"], explanation: bool = False
) -> Translated:
    """A question and its options translated into `to`; nothing is saved. The explanation is translated
    only when asked for, which the page does after the answer (it would give the answer away before).
    A plain `def`: runs in the threadpool."""
    text = study.card_text(card_id)
    if text is None:
        raise api.not_found("Card")
    question, options, why = text
    try:
        q, translated, why_to = ai.translate_card(
            question, options, why if explanation else "", settings.current(), to
        )
    except ai.AIError as problem:
        raise api.ai_error(problem) from None
    return Translated(question=q, options=translated, explanation=why_to)


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=3000)


class Ask(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    history: list[Turn] = Field(
        default_factory=list, max_length=6
    )  # earlier turns, oldest first
    hint: bool = (
        False  # the question is not checked yet: the model gets no right answers
    )


class Asked(BaseModel):
    answer: str


@router.post("/cards/{card_id}/ask")
def ask(card_id: int, body: Ask) -> Asked:
    """An answer to the user's question about one study question, from its note. Nothing is saved: the
    page keeps the few last turns and sends them back. The right answers go to the model unless `hint`
    is set (the page sets it until the question is checked: then the model only guides). A plain `def`: runs in the threadpool."""
    ctx = study.ask_context(card_id, body.hint)
    if ctx is None:
        raise api.not_found("Card")
    try:
        answer = ai.ask_about_card(
            settings.current(),
            title=ctx.note_title,
            body=ctx.note_body,
            question=ctx.question,
            options=ctx.options,
            right=ctx.correct,
            explanation=ctx.explanation,
            history=[(t.role, t.text) for t in body.history],
            message=body.question.strip(),
            hint=body.hint,
        )
    except ai.AIError as problem:
        raise api.ai_error(problem) from None
    return Asked(answer=answer)


@router.post("/{category}/reset", status_code=204)
def reset(category: int, batch: int | None = None) -> None:
    """Mark the cards of the category (or of one batch) as not known; the cards stay."""
    _category(category)
    if batch is not None and batch < 0:
        raise HTTPException(status_code=422, detail="batch must not be negative")
    study.reset(category, batch)
