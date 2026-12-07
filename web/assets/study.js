// The study page: categories -> batches -> cards. Counting and batching are the server's (/api/study);
// this script draws them and walks through the cards. DOM calls only.

const STUDY_ERRORS = {
    not_enabled: "ai_err_not_enabled",
    not_configured: "ai_err_not_configured",
    timeout: "ai_err_timeout",
    failed: "study_err_failed",
};
const NO_PROGRESS = {total: 0, known: 0, stale: 0, notes: 0};

/** @type {{cats: any[], prog: Map<number, any>, cat: any, batches: any[], n: number, all: any[], run: any[], i: number, results: Map<number, any>, busy: boolean, status: any, page: string, tr: any, tjob: number, swapped: boolean, picked: number[]}} */
const state = {cats: [], prog: new Map(), cat: null, batches: [], n: 0, all: [], run: [], i: 0, results: new Map(), busy: false, status: null, page: "home", tr: null, tjob: 0, swapped: false, picked: []};
const closeMenu = wireShell(); // the slide-in menu and the shortcuts button (core.js)
const view = $("#stview");
const catName = (/** @type {any} */ c) => (c.default ? tr("category_default") : c.name);
const pct = (/** @type {number} */ known, /** @type {number} */ total) => (total ? Math.round((known / total) * 100) : 0);
const bar = (/** @type {number} */ known, /** @type {number} */ total) =>
    h("div", {class: "bar", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": total, "aria-valuenow": known}, h("span", {style: "width:" + pct(known, total) + "%"}));
const btn = (/** @type {string} */ label, /** @type {string} */ cls, /** @type {() => void} */ onclick, /** @type {string} */ ic = "") =>
    h("button", {type: "button", class: "btn " + cls, onclick}, ic ? icon(ic, 16) : null, label);

/** @param {string} path @returns {Promise<any>} */
async function getJson(path) {
    const r = await api(path);
    if (!r.ok) throw new Error(String(r.status));
    return r.json();
}

// A yes/no question in the dialog (Cancel is the way out; Esc closes it as "no").
function ask(/** @type {string} */ key) {
    const d = $("#studydialog");
    $("#studydialog-text").textContent = tr(key);
    let yes = false;
    $("#studyyes").onclick = () => {
        yes = true;
        d.close();
    };
    $("#studyno").onclick = () => d.close();
    return new Promise((resolve) => {
        d.onclose = () => resolve(yes);
        d.showModal();
        $("#studyno").focus();
    });
}

function failed(/** @type {() => void} */ retry) {
    view.replaceChildren(h("div", {class: "stcard"}, h("p", {class: "err"}, tr("load_failed")), btn(tr("retry"), "", retry)));
}

function skeleton() {
    view.replaceChildren(sk("100%", 70, "pill"), sk("100%", 70, "pill"));
}

// --- categories

// The sidebar keeps the app's menu; in study mode its middle part lists the study pages: the overview and the categories that have questions.
function drawSide() {
    const item = (/** @type {string} */ label, /** @type {boolean} */ on, /** @type {() => void} */ go, /** @type {string} */ n = "") =>
        h(
            "button",
            {
                type: "button",
                class: "cat" + (on ? " on" : ""),
                "aria-current": on ? "page" : "false",
                onclick: () => {
                    closeMenu(false);
                    go();
                },
            },
            h("span", null, label),
            n ? h("span", {class: "n"}, n) : null,
        );
    $("#studynav").replaceChildren(
        item(tr("study_overview"), state.page === "home", showHome),
        ...state.cats
            .filter((c) => (state.prog.get(c.id) || NO_PROGRESS).total > 0)
            .map((c) => {
                const p = state.prog.get(c.id);
                return item(catName(c), state.page !== "home" && state.cat?.id === c.id, () => showBatches(c), p.known + "/" + p.total);
            }),
    );
}

async function showHome() {
    state.page = "home";
    skeleton();
    try {
        const [cats, prog] = await Promise.all([getJson("/api/categories"), getJson("/api/study")]);
        state.cats = cats;
        state.prog = new Map(prog.map((/** @type {any} */ p) => [p.category_id, p]));
    } catch {
        return failed(showHome);
    }
    drawHome();
    drawSide();
}

function drawHome() {
    state.status = h("p", {class: "ststatus", role: "status"});
    const withNotes = state.cats.filter((c) => c.count > 0);
    view.replaceChildren(
        h("p", {class: "stintro"}, tr("study_intro")),
        AI_READY
            ? h(
                  "section",
                  {class: "stcard aiframe", id: "genbox"},
                  h(
                      "div",
                      {class: "sttools"},
                      btn(tr("study_generate"), "primary", () => generate(false, null), "spark"),
                      btn(tr("study_regen_all"), "", () => generate(true, null), "swap"),
                  ),
                  h("p", {class: "sthint"}, tr("study_generate_hint")),
                  state.status,
              )
            : null,
        freshness(),
        h("div", {class: "sth2"}, h("h2", null, tr("study_categories"))),
        withNotes.length
            ? h("ul", {class: "stlist"}, withNotes.map(categoryRow))
            : h("p", {class: "muted"}, tr("study_empty")),
    );
}

// Are the flashcards up to date? Not when a note has none yet (new notes) or changed since they were written.
const sum = (/** @type {string} */ key) => [...state.prog.values()].reduce((n, p) => n + p[key], 0);

function freshness() {
    const missing = sum("notes"),
        stale = sum("stale");
    if (!missing && !stale) return sum("total") ? h("p", {class: "ststate ok"}, tr("study_state_ok")) : null;
    return h("div", {class: "ststate"}, missing ? h("p", null, tr("study_state_missing", {count: missing})) : null, stale ? h("p", null, tr("study_state_stale", {count: stale})) : null);
}

const chip = (/** @type {number} */ outdated) => h("span", {class: "stchip " + (outdated ? "old" : "ok")}, tr(outdated ? "study_outdated" : "study_fresh"));

function categoryRow(/** @type {any} */ c) {
    const p = state.prog.get(c.id) || NO_PROGRESS;
    const meta = [
        p.total ? tr("study_cards_count", {known: p.known, total: p.total}) : tr("study_no_cards"),
        p.notes ? tr("study_missing", {count: p.notes}) : "",
        p.stale ? tr("study_stale", {count: p.stale}) : "",
    ].filter(Boolean);
    return h(
        "li",
        {class: "strow"},
        h("div", {class: "stinfo"}, h("div", {class: "stname"}, catName(c), p.total ? chip(p.notes || p.stale) : null), h("div", {class: "stmeta muted"}, meta.join(" · ")), bar(p.known, p.total)),
        h(
            "div",
            {class: "stact"},
            p.total ? btn(tr("study_open"), "primary", () => showBatches(c), "book") : null,
            AI_READY ? btn(tr("study_regen_cat"), "", () => generate(true, c), "swap") : null,
            p.known ? btn(tr("study_reset"), "", () => reset(c, null), "filter-x") : null,
        ),
    );
}

// One request a category: a long list of notes must not become one request that times out.
async function generate(/** @type {boolean} */ regenerate, /** @type {any} */ only) {
    if (state.busy) return;
    const targets = (only ? [only] : state.cats).filter((c) => (regenerate ? c.count > 0 : (state.prog.get(c.id) || NO_PROGRESS).notes > 0));
    if (!targets.length) return toast(tr("study_nothing"));
    if (regenerate && !(await ask(only ? "study_confirm_regen_cat" : "study_confirm_regen_all"))) return;
    state.busy = true;
    view.querySelectorAll("button").forEach((/** @type {HTMLButtonElement} */ b) => (b.disabled = true)); // no second run, no leaving half way
    let added = 0,
        failedNotes = 0,
        error = "";
    aiBusy(() => $("#genbox"));
    try {
        for (const [k, c] of targets.entries()) {
            state.status.textContent = tr("study_generating", {done: k + 1, total: targets.length});
            const r = await api("/api/study/generate?category=" + c.id + "&regenerate=" + (regenerate ? 1 : 0), {method: "POST"});
            if (!r.ok) {
                error = (await r.json().catch(() => null))?.detail?.code || "failed";
                break;
            }
            const g = await r.json();
            added += g.added;
            failedNotes += g.failed;
        }
    } catch {
        error = "failed";
    } finally {
        aiBusy(null);
        state.busy = false;
    }
    if (error) toast(tr(STUDY_ERRORS[error] || "study_err_failed"), "bad", 4000);
    else if (failedNotes) toast(tr("study_done_failed", {added, failed: failedNotes}), "bad", 4000);
    else toast(tr("study_done", {added}), "ok");
    showHome();
}

async function reset(/** @type {any} */ c, /** @type {number | null} */ batch) {
    if (!(await ask("study_confirm_reset"))) return;
    const r = await api("/api/study/" + c.id + "/reset" + (batch === null ? "" : "?batch=" + batch), {method: "POST"});
    if (!r.ok) return toast(tr("study_reset_failed"), "bad", 3000);
    toast(tr("study_reset_done"), "ok");
    batch === null ? showHome() : showBatches(c);
}

// --- batches

async function showBatches(/** @type {any} */ c) {
    state.cat = c;
    state.page = "batches";
    skeleton();
    try {
        const [batches, prog] = await Promise.all([getJson("/api/study/" + c.id + "/batches"), getJson("/api/study")]);
        state.batches = batches;
        state.prog = new Map(prog.map((/** @type {any} */ p) => [p.category_id, p]));
    } catch {
        return failed(() => showBatches(c));
    }
    if (!state.batches.length) return showHome();
    drawSide();
    view.replaceChildren(
        h("div", {class: "sth2"}, btn(tr("study_categories"), "", showHome, "chevron-left"), h("h2", null, catName(c))),
        h("ul", {class: "stlist"}, state.batches.map(batchRow)),
    );
}

function batchRow(/** @type {any} */ b) {
    const done = b.known === b.total;
    return h(
        "li",
        {class: "strow"},
        h(
            "div",
            {class: "stinfo"},
            h("div", {class: "stname"}, tr("study_batch", {n: b.n + 1}), done ? h("span", {class: "stdone"}, tr("study_batch_done")) : null, h("span", {class: "sttitle"}, b.title)),
            h("div", {class: "stmeta muted"}, tr("study_cards_count", {known: b.known, total: b.total})),
            bar(b.known, b.total),
        ),
        h(
            "div",
            {class: "stact"},
            btn(done ? tr("study_batch_again") : tr("study_batch_start"), "primary", () => startBatch(b.n), "book"),
            b.known ? btn(tr("study_reset"), "", () => reset(state.cat, b.n), "filter-x") : null,
        ),
    );
}

// --- cards

async function startBatch(/** @type {number} */ n) {
    try {
        state.all = await getJson("/api/study/" + state.cat.id + "/batches/" + n);
    } catch {
        return failed(() => startBatch(n));
    }
    state.n = n;
    run(state.all);
}

function run(/** @type {any[]} */ cards) {
    state.page = "session";
    state.run = cards;
    state.i = 0;
    state.results = new Map(); // card id → the answer given in this run, for going back
    nextCard(0);
}

// Another question (step -1 back, 1 on; skipping one leaves it unanswered, so it counts as not known): nothing ticked, no translation (a translation belongs to one question).
function nextCard(/** @type {number} */ step) {
    state.i += step;
    state.picked = [];
    state.tjob++;
    state.tr = null;
    state.swapped = false;
    aiBusy(null);
    drawCard();
}

// --- translating a question (the same strip button as on a note; nothing is saved)

const target = (/** @type {any} */ card) => ((noteLang(card.question + " " + card.options.join(" ")) === "pl") !== state.swapped ? "en" : "pl");

// The translation of the question and its options; once the question is answered, of the explanation too
// (the server translates it only on request: before the answer it would give the answer away).
async function translateCard(/** @type {any} */ card, /** @type {boolean} */ silent = false) {
    const mine = ++state.tjob,
        to = target(card);
    if (!silent) {
        state.tr = {state: "loading", to, minH: ($(".qopts") || {offsetHeight: 0}).offsetHeight};
        drawCard();
        aiBusy(() => $(".flash"));
    }
    let next;
    try {
        const r = await api("/api/study/cards/" + card.id + "/translate?to=" + to + "&explanation=" + (state.results.has(card.id) ? 1 : 0), {method: "POST"});
        if (r.ok) {
            const d = await r.json();
            next = {state: "done", to, q: d.question, options: d.options, why: d.explanation};
        } else {
            const d = (await r.json().catch(() => ({}))).detail;
            next = {state: "error", to, msg: tr(AI_ERRORS[d && d.code] || "ai_err_failed")};
        }
    } catch (e) {
        if (e.message === "not authenticated") return;
        next = {state: "error", to, msg: tr("ai_err_failed")};
    }
    if (mine !== state.tjob) return; // another question, or another direction, came meanwhile
    if (!silent) aiBusy(null);
    if (silent && next.state === "error") return; // keep what is shown
    state.tr = next;
    drawCard();
}

const closeTranslation = () => {
    state.tjob++;
    state.tr = null;
    state.swapped = false;
    aiBusy(null);
    drawCard();
};

function translateStrip(/** @type {any} */ card) {
    if (!AI_READY) return null;
    const label = translateLabel(target(card));
    return h(
        "div",
        {class: "aistrip"},
        h("button", {type: "button", class: "btn aibtn" + (state.tr ? " act" : ""), "aria-pressed": state.tr ? "true" : "false", title: label + " (AI)", onclick: () => (state.tr ? closeTranslation() : translateCard(card))}, icon("languages", 15), label),
        state.tr && state.tr.state !== "loading"
            ? h("button", {type: "button", class: "btn icon", "aria-label": tr("translate_swap"), title: tr("translate_swap"), onclick: () => ((state.swapped = !state.swapped), translateCard(card))}, icon("swap", 16))
            : null,
        h("span", {class: "grow"}),
        aiTag(),
    );
}

// After answering, an option says what it was by icon and text, not by colour alone.
const flag = (/** @type {any} */ res, /** @type {number} */ k) =>
    res.right.includes(k)
        ? h("span", {class: "qflag"}, icon("check-circle", 16), h("span", {class: "sr"}, tr("study_opt_right")))
        : res.choice.includes(k)
          ? h("span", {class: "qflag"}, icon("x", 16), h("span", {class: "sr"}, tr("study_opt_wrong")))
          : null;

function drawCard() {
    if (state.i >= state.run.length) return drawSummary();
    const card = state.run[state.i],
        res = state.results.get(card.id);
    const t = state.tr && state.tr.state === "done" ? state.tr : null; // what is shown: the translation or the original
    const inputs = card.options.map((/** @type {string} */ _, /** @type {number} */ k) =>
        h("input", {type: card.multiple ? "checkbox" : "radio", name: "opt", value: String(k), disabled: !!res, checked: res ? res.choice.includes(k) : state.picked.includes(k)}),
    );
    const check = btn(tr("study_check"), "primary", () => answer(card, inputs.filter((i) => i.checked).map((i) => Number(i.value))), "check-circle");
    check.disabled = !state.picked.length; // until something is ticked (a redraw keeps the ticks)
    inputs.forEach(
        (i) =>
            (i.onchange = () => {
                state.picked = inputs.flatMap((x, k) => (x.checked ? [k] : []));
                check.disabled = !state.picked.length;
            }),
    );
    const last = state.i + 1 >= state.run.length;
    const next = btn(tr(last ? "study_finish" : res ? "study_continue" : "study_skip"), res || last ? "primary" : "", () => nextCard(1), "chevron-right"); // an unanswered one can be skipped
    const prev = btn(tr("study_prev"), "", () => nextCard(-1), "chevron-left");
    prev.disabled = state.i === 0;
    const options = card.options.map((/** @type {string} */ text, /** @type {number} */ k) =>
        h("label", {class: "qopt" + (res ? (res.right.includes(k) ? " right" : res.choice.includes(k) ? " wrong" : "") : "")}, inputs[k], h("span", {class: "qtext"}, t ? t.options[k] : text), res ? flag(res, k) : null),
    );
    view.replaceChildren(
        h("div", {class: "sth2"}, btn(tr("study_to_batches"), "", () => showBatches(state.cat), "chevron-left"), h("h2", null, tr("study_batch", {n: state.n + 1}) + " · " + state.batches[state.n].title + " · " + tr("study_card_of", {n: state.i + 1, total: state.run.length}))),
        h(
            "section",
            {class: "stcard flash"},
            translateStrip(card),
            h("div", {class: "flashlabel"}, tr("study_question")),
            h("p", {class: "flashq", id: "qtext"}, t ? t.q : card.question),
            h("p", {class: "sthint"}, tr(card.multiple ? "study_pick_many" : "study_pick_one")),
            state.tr && state.tr.state === "error" ? h("div", {class: "err aierr", role: "alert"}, state.tr.msg, " ", btn(tr("retry"), "", () => translateCard(card))) : null,
            state.tr && state.tr.state === "loading"
                ? h("div", {class: "aithink", role: "status", style: "min-height:" + state.tr.minH + "px"}, icon("spark", 30), h("span", null, tr("translating")))
                : h("div", {class: "qopts", role: "group", "aria-labelledby": "qtext"}, options),
            res
                ? h(
                      "div",
                      {class: "qres " + (res.correct ? "ok" : "bad"), role: "status"},
                      h("strong", null, tr(res.correct ? "study_right" : "study_wrong")),
                      res.explanation ? h("p", null, h("span", {class: "flashlabel"}, tr("study_explanation")), h("br"), (t && t.why) || res.explanation) : null,
                  )
                : null,
            h("div", {class: "stact"}, prev, res ? null : check, next),
        ),
    );
    if (res) next.focus(); // Enter goes on
}

// The server grades (it keeps the right answers until now) and remembers the result.
async function answer(/** @type {any} */ card, /** @type {number[]} */ choice) {
    $("#stview").querySelectorAll("button").forEach((/** @type {HTMLButtonElement} */ b) => (b.disabled = true)); // one answer per click
    const r = await api("/api/study/cards/" + card.id + "/answer", json("POST", {choice}));
    if (!r.ok) {
        toast(tr("study_save_failed"), "bad", 3000);
        return drawCard();
    }
    const res = await r.json();
    if (card.known !== res.correct) {
        state.prog.get(state.cat.id).known += res.correct ? 1 : -1; // the sidebar count follows the answers
        drawSide();
    }
    card.known = res.correct;
    state.results.set(card.id, {...res, choice});
    drawCard();
    if (state.tr && state.tr.state === "done") translateCard(card, true); // the explanation too, quietly
}

function drawSummary() {
    const missed = state.all.filter((c) => !c.known);
    const known = state.all.length - missed.length;
    view.replaceChildren(
        h(
            "section",
            {class: "stcard"},
            h("h2", null, tr("study_summary_h")),
            h("p", null, tr("study_summary", {known, total: state.all.length})),
            bar(known, state.all.length),
            h(
                "div",
                {class: "stact", style: "margin-top:16px"},
                missed.length ? btn(tr("study_repeat"), "primary", () => run(missed)) : null,
                state.n + 1 < state.batches.length ? btn(tr("study_next"), missed.length ? "" : "primary", () => startBatch(state.n + 1), "chevron-right") : null,
                btn(tr("study_to_batches"), "", () => showBatches(state.cat)),
            ),
        ),
    );
}

fillIcons();
setAiReady(AI_READY);
showHome();
