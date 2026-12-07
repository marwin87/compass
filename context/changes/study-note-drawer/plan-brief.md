# Study Mode Drawer — Plan Brief

> Full plan: `context/changes/study-note-drawer/plan.md`

## What & Why

After answering a study question the user cannot get back to the note it came from, or ask why. A drawer next
to the question (tabs **Notatka** and **Zapytaj AI**) ties the test to learning without leaving the batch.

## Starting Point

`/study` grades questions server-side and keeps the run in page memory. It loads no note renderer; a card knows
its note (`note_id`) but the answer result does not say it. One-shot AI calls (`ai.ask`) and card translation
are the patterns to follow.

## Desired End State

Checking an answer shows a "Notatka: …" chip (and, with AI, "Zapytaj AI"). The drawer opens beside the
question (bottom sheet on phones), shows the note like the reader and answers questions about it. Position in
the batch, ticks and results are untouched.

## Key Decisions Made

| Decision | Choice | Why |
| --- | --- | --- |
| Where the note opens | Drawer in Study (not a new tab) | Keeps progress and lets the user compare question and note |
| Reader on Study | Move `fold/dist/hlNodes` to `reader.pure.js`, load reader on both pages | One renderer, no stubs |
| Mobile | Bottom sheet | Question stays visible |
| AI reply | One response via `ai.ask`, language of the question, no citations | Existing pattern, simple tests |
| Conversations | Not saved; short client history | YAGNI |
| Spoilers | Hint mode never sends `correct`/explanation to the model | `/answer` already reveals them, so the prompt is the real guard |
| Variant B (excerpt) | Out of scope | Needs schema + generation change |

## Scope

**In scope:** note drawer, "Zapytaj AI" after checking, hint before checking, strings, tests, STYLE_GUIDE.
**Out of scope:** stored excerpts/highlight, saved chats, streaming, deep links, spaced repetition.

## Architecture / Approach

`Result` gains `note_id/note_title`; the page fetches `GET /api/notes/{id}` and renders it with the shared
reader. One new endpoint `POST /api/study/cards/{id}/ask {question, history, hint}`; the mode is sent by the
client.

## Phases at a Glance

| Phase | What it delivers | Key risk |
| --- | --- | --- |
| 1. Source note drawer | Chip + drawer with the rendered note | Reader helpers move out of `app.js`; focus/keyboard in the drawer |
| 2. Ask AI (after checking) | AI tab, one endpoint, tests with `Fake` | Prompt quality; shortcut keys vs input |
| 3. Hint before checking | Same tab in hint mode | Model may still hint too much from the note |

**Prerequisites:** none. **Estimated effort:** ~3 sessions, one per phase.

## Open Risks & Assumptions

- `reader.ui.js` may use more globals than `hlNodes` (checked in phase 1, step 2).
- Hint mode cannot guarantee zero spoilers (the note holds the answer); the UI labels it a hint.

## Success Criteria (Summary)

- Answer a question, open the note and ask the AI, then carry on with the batch — nothing lost.
- No change to the notes page; full test suite green.
