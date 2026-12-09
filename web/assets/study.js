// The study page: categories -> batches -> cards. Counting and batching are the server's (/api/study);
// this script draws them and walks through the cards. DOM calls only.

const STUDY_ERRORS = {
    not_enabled: "ai_err_not_enabled",
    not_configured: "ai_err_not_configured",
    timeout: "ai_err_timeout",
    failed: "study_err_failed",
};
const NO_PROGRESS = {total: 0, known: 0, stale: 0, notes: 0};

/** @type {{cats: any[], prog: Map<number, any>, cat: any, batches: any[], n: number, all: any[], run: any[], i: number, results: Map<number, any>, busy: boolean, status: any, page: string, next: any, keys: any, tr: any, tjob: number, swapped: boolean, picked: number[]}} */
const state = {cats: [], prog: new Map(), cat: null, batches: [], n: 0, all: [], run: [], i: 0, results: new Map(), busy: false, status: null, page: "home", next: null, keys: null, tr: null, tjob: 0, swapped: false, picked: []};
const closeMenu = wireShell(); // the slide-in menu and the shortcuts button (core.js)
const view = $("#stview");
const catName = (/** @type {any} */ c) => (c.default ? tr("category_default") : c.name);
const pct = (/** @type {number} */ known, /** @type {number} */ total) => (total ? Math.round((known / total) * 100) : 0);
const bar = (/** @type {number} */ known, /** @type {number} */ total) =>
    h("div", {class: "bar", role: "progressbar", "aria-valuemin": 0, "aria-valuemax": total, "aria-valuenow": known}, h("span", {style: "width:" + pct(known, total) + "%"}));
// The path above a batch page or a question: each part leads one level up, the last one is where you are (`last` is its element).
const crumbs = (/** @type {[string, () => void][]} */ ups, /** @type {any} */ last, big = false) =>
    h("nav", {class: "crumbs" + (big ? " big" : ""), "aria-label": tr("study_path")}, ups.flatMap(([label, go]) => [h("button", {type: "button", class: "crumb", onclick: go}, label), h("span", {class: "crumbsep", "aria-hidden": "true"}, icon("chevron-right", 13))]), last);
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
    closeDrawer();
    state.page = "home";
    skeleton();
    try {
        const [cats, prog] = await Promise.all([getJson("/api/categories"), getJson("/api/study")]);
        state.cats = cats;
        state.prog = new Map(prog.map((/** @type {any} */ p) => [p.category_id, p]));
    } catch {
        return failed(showHome);
    }
    await findNext();
    drawHome();
    drawSide();
}

// Where to go on: the category in progress (else the first one not finished) and its first unfinished batch.
async function findNext() {
    state.next = null;
    const open = state.cats.filter((c) => {
        const p = state.prog.get(c.id);
        return p && p.known < p.total;
    });
    const cat = open.find((c) => state.prog.get(c.id).known > 0) || open[0];
    if (!cat) return;
    try {
        const batches = await getJson("/api/study/" + cat.id + "/batches");
        const batch = batches.find((/** @type {any} */ b) => b.known < b.total);
        if (batch) state.next = {cat, batches, batch};
    } catch {
        // the shortcut is optional: without it the categories are still there
    }
}

const ring = (/** @type {number} */ known, /** @type {number} */ total, big = false) =>
    h("div", {class: "ring" + (big ? " big" : "") + (total && known === total ? " done" : ""), style: "--p:" + pct(known, total), role: "img", "aria-label": pct(known, total) + "%"}, h("b", null, big ? known + "/" + total : pct(known, total) + "%"));

function drawHome() {
    state.status = h("p", {class: "ststatus", role: "status"});
    const withNotes = state.cats.filter((c) => c.count > 0);
    const intro = h("p", {class: "stintro"}, tr("study_intro"));
    view.replaceChildren(
        ...[
        AI_READY
            ? h(
                  "section",
                  {class: "sttop", id: "genbox"},
                  h("div", {class: "sttoprow"}, intro, h("div", {class: "sttools"}, btn(tr("study_regen_all"), "aibtn", () => generate(true, null), "swap"), btn(tr("study_generate"), "aibtn fill", () => generate(false, null), "spark"), aiTag())),
                  h("p", {class: "sthint"}, tr("study_generate_hint")),
                  state.status,
              )
            : intro,
        freshness(),
        resume(),
        h("div", {class: "sth2"}, h("h2", null, tr("study_categories"))),
        withNotes.length ? h("ul", {class: "stgrid"}, withNotes.map(categoryCard)) : h("p", {class: "muted"}, tr("study_empty")),
        ].filter(Boolean), // a null would be drawn as the text "null"
    );
}

// "Continue": the next unfinished batch, one click away.
function resume() {
    const n = state.next;
    if (!n) return null;
    const p = state.prog.get(n.cat.id);
    return h(
        "section",
        {class: "sthero"},
        ring(p.known, p.total, true),
        h("div", {class: "stinfo"}, h("small", {class: "muted"}, tr("study_resume")), h("h3", null, catName(n.cat) + " · " + tr("study_batch", {n: n.batch.n + 1})), h("p", {class: "muted"}, n.batch.title)),
        btn(tr("study_continue"), "primary", () => {
            state.cat = n.cat;
            state.batches = n.batches;
            startBatch(n.batch.n);
        }, "chevron-right"),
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

// The rare actions (regenerate, reset) live in a small menu, so the card has one obvious button.
function closeMenus(/** @type {Element | null} */ except) {
    document.querySelectorAll(".stpop").forEach((/** @type {any} */ pop) => {
        if (pop === except || pop.hidden) return;
        pop.hidden = true;
        pop.previousElementSibling.setAttribute("aria-expanded", "false");
    });
}
document.addEventListener("click", () => closeMenus(null));
document.addEventListener("keydown", (e) => e.key === "Escape" && closeMenus(null));

function moreMenu(/** @type {any[]} */ items) {
    if (!items.length) return null;
    const pop = h("div", {class: "stpop", hidden: true}, items.map((/** @type {any} */ [ic, key, go]) => btn(tr(key), "ghost", () => {
        closeMenus(null);
        go();
    }, ic)));
    const toggle = h("button", {type: "button", class: "btn icon", "aria-label": tr("study_more"), title: tr("study_more"), "aria-haspopup": "true", "aria-expanded": "false", onclick: (/** @type {Event} */ e) => {
        e.stopPropagation(); // the click that opens it must not reach the one that closes all
        closeMenus(pop);
        pop.hidden = !pop.hidden;
        toggle.setAttribute("aria-expanded", String(!pop.hidden));
    }}, icon("more", 18));
    return h("div", {class: "stmenu"}, toggle, pop);
}

function categoryCard(/** @type {any} */ c) {
    const p = state.prog.get(c.id) || NO_PROGRESS;
    if (!p.total)
        return h(
            "li",
            {class: "stcat empty"},
            h("div", {class: "stname"}, catName(c)),
            h("div", {class: "stmeta muted"}, [tr("study_no_cards"), p.notes ? tr("study_missing", {count: p.notes}) : ""].filter(Boolean).join(" · ")),
            AI_READY && p.notes ? h("div", {class: "stact"}, btn(tr("study_gen_cat"), "aibtn", () => generate(false, c), "spark")) : null,
        );
    const outdated = p.notes + p.stale;
    const notes = [p.notes ? tr("study_missing", {count: p.notes}) : "", p.stale ? tr("study_stale", {count: p.stale}) : ""].filter(Boolean);
    return h(
        "li",
        {class: "stcat" + (p.known === p.total ? " done" : p.known ? " cur" : "")},
        h("div", {class: "sthd"}, ring(p.known, p.total), h("div", {class: "stinfo"}, h("div", {class: "stname"}, catName(c)), h("div", {class: "stmeta muted"}, tr("study_cards_count", {known: p.known, total: p.total}))), moreMenu([AI_READY ? ["swap", "study_regen_cat", () => generate(true, c)] : null, p.known ? ["filter-x", "study_reset", () => reset(c, null)] : null].filter(Boolean))),
        h("div", {class: "stnotes"}, chip(outdated), notes.length ? h("span", {class: "muted"}, notes.join(" · ")) : null),
        h("div", {class: "stact"}, btn(tr(p.known === p.total ? "study_batch_again" : "study_open"), p.known === p.total ? "" : "primary", () => showBatches(c), p.known === p.total ? "repeat" : "book")),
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
        error = "",
        stopped = false;
    // The run has an id of its own, sent with every request, so "stop" reaches this run and no later one.
    const run = Date.now().toString(36) + Math.random().toString(36).slice(2);
    const ctrl = new AbortController();
    const stop = btn(tr("study_stop"), "", () => {
        stopped = true;
        stop.disabled = true;
        state.status.textContent = tr("study_stopping");
        ctrl.abort(); // the page is free at once; the server ends the run after the note it is writing
        api("/api/study/stop?run=" + run, {method: "POST"}).catch(() => {});
    }, "x");
    $("#genbox").append(stop);
    aiBusy(() => $("#genbox"));
    try {
        for (const [k, c] of targets.entries()) {
            if (stopped) break;
            state.status.textContent = tr("study_generating", {done: k + 1, total: targets.length});
            const r = await api("/api/study/generate?category=" + c.id + "&regenerate=" + (regenerate ? 1 : 0) + "&run=" + run, {method: "POST", signal: ctrl.signal});
            if (!r.ok) {
                error = (await r.json().catch(() => null))?.detail?.code || "failed";
                break;
            }
            const g = await r.json();
            added += g.added;
            failedNotes += g.failed;
            if (g.stopped) stopped = true;
        }
    } catch {
        error = stopped ? "" : "failed"; // an aborted request is the stop, not a failure
    } finally {
        aiBusy(null);
        state.busy = false;
    }
    if (stopped) toast(tr("study_stopped"), "ok", 4000);
    else if (error) toast(tr(STUDY_ERRORS[error] || "study_err_failed"), "bad", 4000);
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
    closeDrawer();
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
    const current = state.batches.find((/** @type {any} */ b) => b.known < b.total); // the one to go on with
    const total = state.batches.reduce((/** @type {number} */ n, /** @type {any} */ b) => n + b.total, 0);
    view.replaceChildren(
        h("div", {class: "sth2"}, crumbs([[tr("study_overview"), showHome]], h("h2", {class: "sttitle2", "aria-current": "page"}, catName(c)), true), h("span", {class: "muted"}, tr("study_batches_meta", {total, n: state.batches.length}))),
        h("ul", {class: "stbatches"}, state.batches.map((/** @type {any} */ b) => batchTile(b, b === current))),
    );
}

// A batch as a tile: one segment per question (green: known), its state and one button.
function batchTile(/** @type {any} */ b, /** @type {boolean} */ current) {
    const done = b.known === b.total;
    return h(
        "li",
        {class: "stbatch" + (done ? " done" : current ? " cur" : "")},
        h(
            "div",
            {class: "sthd"},
            h("div", {class: "stinfo"}, h("div", {class: "stname"}, tr("study_batch", {n: b.n + 1}), done ? h("span", {class: "stdone"}, tr("study_batch_done")) : null), h("div", {class: "sttitle"}, b.title)),
            moreMenu(b.known ? [b.known < b.total ? ["swap", "study_batch_all", () => startBatch(b.n, true)] : null, ["filter-x", "study_reset", () => reset(state.cat, b.n)]].filter(Boolean) : []),
        ),
        h("div", {class: "dots", "aria-hidden": "true"}, Array.from({length: b.total}, (_, k) => h("i", {class: k < b.known ? "g" : ""}))),
        h("div", {class: "stmeta muted"}, tr("study_cards_count", {known: b.known, total: b.total})),
        h("div", {class: "stact"}, btn(tr(done ? "study_batch_again" : b.known ? "study_batch_continue" : "study_batch_start"), current ? "primary" : "", () => startBatch(b.n, done), done ? "repeat" : b.known ? "chevrons-right" : "book")),
    );
}

// --- cards

// A batch with some answers already right goes on with the rest; `all` (or nothing answered yet, or everything known) runs the whole batch.
async function startBatch(/** @type {number} */ n, all = false) {
    try {
        state.all = await getJson("/api/study/" + state.cat.id + "/batches/" + n);
    } catch {
        return failed(() => startBatch(n, all));
    }
    state.n = n;
    const rest = state.all.filter((/** @type {any} */ c) => !c.known);
    run(all || !rest.length ? state.all : rest);
}

function run(/** @type {any[]} */ cards) {
    state.page = "session";
    state.run = [...cards]; // a random order on every run (the server's batch keeps its fixed one)
    for (let i = state.run.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [state.run[i], state.run[j]] = [state.run[j], state.run[i]];
    }
    state.i = 0;
    state.results = new Map(); // card id → the answer given in this run, for going back
    nextCard(0);
}

// Another question (step -1 back, 1 on; skipping one leaves it unanswered, so it counts as not known): nothing ticked, no translation (a translation belongs to one question).
function nextCard(/** @type {number} */ step) {
    state.i += step;
    state.picked = [];
    syncDrawer();
    state.tjob++;
    state.tr = null;
    state.swapped = false;
    aiBusy(null);
    drawCard();
}

// --- the drawer: the note a question came from and a talk with the AI about it, beside the question (it lives outside #stview, so a redraw of the question keeps it)
/** @type {{open: boolean, id: number, want: number, note: any, status: string, opener: any, tab: string, chat: any, draft: string}} */
const drawer = {open: false, id: 0, want: 0, note: null, status: "idle", opener: null, tab: "note", chat: null, draft: ""};
const SUGGESTIONS = ["study_ask_sug_1", "study_ask_sug_2", "study_ask_sug_3"];
const HINT_SUGGESTIONS = ["study_hint_sug_1", "study_hint_sug_2", "study_hint_sug_3"];

const currentCard = () => state.run[state.i];

function closeDrawer(/** @type {boolean} */ back = false) {
    if (!drawer.open) return;
    drawer.open = false;
    $("#stdrawer").hidden = true;
    $("#app").classList.remove("drawer");
    if (back && drawer.opener?.isConnected) drawer.opener.focus();
}
$("#sdclose").onclick = () => closeDrawer(true);

// The AI tab works on any question of a run: before checking it only gives hints (the server then sends no right answers to the model).
const canAsk = () => AI_READY && state.page === "session" && !!currentCard();
const hinting = () => !state.results.has(currentCard().id);

function drawTabs() {
    const tab = (/** @type {string} */ id, /** @type {string} */ ic, /** @type {string} */ label) =>
        h("button", {type: "button", role: "tab", class: "sdtab", id: "sdtab-" + id, "aria-selected": String(drawer.tab === id), onclick: () => ((drawer.tab = id), drawDrawer(), $("#sdtab-" + id).focus())}, icon(ic, 15), label);
    $("#sdtabs").replaceChildren(...(drawer.want ? [tab("note", "file", tr("study_drawer_note"))] : []), ...(canAsk() ? [tab("ai", "spark", tr("study_ask_ai"))] : []));
    $("#sdbody").setAttribute("aria-labelledby", "sdtab-" + drawer.tab);
}

function drawDrawer() {
    if (drawer.tab === "note" && !drawer.want) drawer.tab = "ai"; // the note is known once the question is checked
    if (drawer.tab === "ai" && !canAsk()) {
        if (!drawer.want) return closeDrawer();
        drawer.tab = "note";
    }
    drawTabs();
    const body = $("#sdbody");
    if (drawer.tab === "ai") return drawAsk(body);
    if (drawer.id !== drawer.want || drawer.status === "idle") return void loadNote(drawer.want); // the note of the question the drawer was opened for
    if (drawer.status === "loading") body.replaceChildren(sk("100%", 20, "pill"), sk("100%", 20, "pill"), sk("70%", 20, "pill"));
    else if (drawer.status === "error") body.replaceChildren(h("p", {class: "err", role: "alert"}, tr("study_note_failed"), " ", btn(tr("retry"), "", () => loadNote(drawer.id))));
    else if (drawer.note) body.replaceChildren(h("h3", {class: "sdtitle"}, drawer.note.title), readerBody(drawer.note, [], undefined));
}

async function loadNote(/** @type {number} */ id) {
    drawer.id = id;
    drawer.status = "loading";
    drawDrawer();
    try {
        const note = await getJson("/api/notes/" + id);
        if (drawer.id !== id) return; // another note was asked for meanwhile
        drawer.note = note;
        drawer.status = "done";
    } catch {
        if (drawer.id !== id) return;
        drawer.status = "error";
    }
    drawDrawer();
}

function openDrawer(/** @type {string} */ tab, /** @type {any} */ opener, /** @type {number} */ noteId) {
    drawer.open = true;
    drawer.opener = opener;
    drawer.tab = tab;
    $("#stdrawer").hidden = false;
    $("#app").classList.add("drawer");
    drawer.want = noteId;
    drawDrawer();
    $("#sdtab-" + tab)?.focus();
}

// Another question: the talk belongs to one question, so it starts again; the note stays.
function syncDrawer() {
    drawer.chat = null;
    drawer.draft = "";
    const card = currentCard();
    drawer.want = (card && state.results.get(card.id)?.note_id) || 0; // an unchecked question shows no note
    if (drawer.open) drawDrawer();
}

// --- asking the AI about the checked question (nothing is saved; the last turns are sent back with every message)
function drawAsk(/** @type {HTMLElement} */ body) {
    const card = currentCard();
    if (!drawer.chat || drawer.chat.card !== card.id) drawer.chat = {card: card.id, msgs: [], busy: false, err: ""};
    const chat = drawer.chat;
    const input = h("input", {type: "text", class: "sdinput", maxlength: 500, autocomplete: "off", placeholder: tr("study_ask_ph"), "aria-label": tr("study_ask_ph"), value: drawer.draft, disabled: chat.busy});
    input.oninput = () => (drawer.draft = input.value);
    const send = h("button", {type: "submit", class: "btn primary", disabled: chat.busy}, tr("study_ask_send"));
    const form = h("form", {class: "sdform", onsubmit: (/** @type {Event} */ e) => (e.preventDefault(), sendAsk(input.value))}, input, send);
    const msgs = chat.msgs.map((/** @type {any} */ m) => h("div", {class: "sdmsg " + (m.role === "user" ? "u" : "a")}, m.text.split(/\n{2,}/).map((/** @type {string} */ para) => h("p", null, para))));
    if (chat.busy) msgs.push(h("div", {class: "sdmsg a", role: "status"}, tr("study_ask_thinking")));
    if (chat.err) msgs.push(h("div", {class: "err", role: "alert"}, chat.err, " ", btn(tr("retry"), "", () => sendAsk(chat.last))));
    const hint = hinting();
    const note = hint ? h("p", {class: "sdhint muted"}, tr("study_ask_hint_note")) : null;
    const sug = chat.msgs.length || chat.busy ? null : h("div", {class: "sdsug"}, (hint ? HINT_SUGGESTIONS : SUGGESTIONS).map((k) => h("button", {type: "button", class: "btn", onclick: () => sendAsk(tr(k))}, tr(k))));
    body.replaceChildren(h("div", {class: "sdai"}, h("div", {class: "sdmsgs"}, note, sug, msgs), form));
    body.scrollTop = body.scrollHeight;
    if (!chat.busy && document.activeElement === document.body) input.focus();
}

async function sendAsk(/** @type {string} */ text) {
    const chat = drawer.chat;
    text = text.trim();
    if (!chat || chat.busy || !text) return;
    const card = currentCard();
    const retry = !!chat.err && text === chat.last; // the same message again: it is already in the list
    chat.err = "";
    if (!retry) chat.msgs.push({role: "user", text});
    const history = chat.msgs.slice(0, -1).slice(-6).map((/** @type {any} */ m) => ({role: m.role, text: m.text})); // the turns before this message
    chat.last = text;
    chat.busy = true;
    drawer.draft = "";
    drawDrawer();
    let reply = "";
    try {
        const r = await api("/api/study/cards/" + card.id + "/ask", json("POST", {question: text, history, hint: !state.results.has(card.id)}));
        if (r.ok) reply = (await r.json()).answer;
        else chat.err = tr(AI_ERRORS[((await r.json().catch(() => ({}))).detail || {}).code] || "ai_err_failed");
    } catch (e) {
        if (e.message === "not authenticated") return;
        chat.err = tr("ai_err_failed");
    }
    chat.busy = false;
    if (reply) chat.msgs.push({role: "assistant", text: reply});
    if (drawer.chat === chat && drawer.open) drawDrawer();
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

const LETTERS = "ABCDEF";

// Before the question is checked: a hint from the AI (it is not told the right answer).
function hintChip() {
    if (!AI_READY) return null;
    const b = h("button", {type: "button", class: "btn qnote aibtn", "aria-expanded": drawer.open && drawer.tab === "ai" ? "true" : "false", onclick: () => openDrawer("ai", b, 0)}, icon("spark", 15), tr("study_hint_ai"));
    return h("div", {class: "qnotes"}, b);
}

// The note the question came from; it opens in the drawer, the question stays where it is.
function noteChip(/** @type {any} */ res) {
    const chip = h("button", {type: "button", class: "btn qnote", "aria-expanded": drawer.open && drawer.tab === "note" && drawer.id === res.note_id ? "true" : "false", onclick: () => openDrawer("note", chip, res.note_id)}, icon("file", 15), tr("study_note_chip", {title: res.note_title}));
    if (!canAsk()) return chip;
    const ask = h("button", {type: "button", class: "btn qnote aibtn", "aria-expanded": drawer.open && drawer.tab === "ai" ? "true" : "false", onclick: () => openDrawer("ai", ask, res.note_id)}, icon("spark", 15), tr("study_ask_ai"));
    return h("div", {class: "qnotes"}, chip, ask);
}

// The run as one bar: a segment per question (green right, red wrong, blue now); a click jumps there.
function progressBar() {
    return h(
        "div",
        {class: "qprog"},
        state.run.map((/** @type {any} */ c, /** @type {number} */ k) => {
            const r = state.results.get(c.id);
            return h("button", {type: "button", class: "seg" + (r ? (r.correct ? " g" : " r") : "") + (k === state.i ? " cur" : ""), "aria-label": tr("study_card_of", {n: k + 1, total: state.run.length}), "aria-current": k === state.i ? "step" : "false", onclick: () => nextCard(k - state.i)});
        }),
    );
}

function drawCard() {
    if (state.i >= state.run.length) return drawSummary();
    const card = state.run[state.i],
        res = state.results.get(card.id);
    const t = state.tr && state.tr.state === "done" ? state.tr : null; // what is shown: the translation or the original
    const inputs = card.options.map((/** @type {string} */ _, /** @type {number} */ k) =>
        h("input", {type: card.multiple ? "checkbox" : "radio", name: "opt", class: "qin", value: String(k), disabled: !!res, checked: res ? res.choice.includes(k) : state.picked.includes(k)}),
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
    // The keyboard: A-D (or 1-4) pick an option, Enter checks and then goes on.
    state.keys = {
        count: inputs.length,
        pick: (/** @type {number} */ k) => {
            if (res) return;
            inputs[k].checked = card.multiple ? !inputs[k].checked : true;
            inputs[k].dispatchEvent(new Event("change"));
            inputs[k].focus();
        },
        enter: () => (res ? nextCard(1) : state.picked.length && check.click()),
    };
    const last = state.i + 1 >= state.run.length;
    const next = btn(tr(last ? "study_finish" : "study_continue"), "primary", () => nextCard(1), "chevron-right");
    const prev = btn(tr("study_prev"), "", () => nextCard(-1), "chevron-left");
    prev.disabled = state.i === 0;
    const options = card.options.map((/** @type {string} */ text, /** @type {number} */ k) =>
        h("label", {class: "qopt" + (res ? (res.right.includes(k) ? " right" : res.choice.includes(k) ? " wrong" : "") : "")}, inputs[k], h("kbd", {"aria-hidden": "true"}, LETTERS[k]), h("span", {class: "qtext"}, t ? t.options[k] : text), res ? flag(res, k) : null),
    );
    view.replaceChildren(
        h(
            "div",
            {class: "qbar"},
            crumbs([[catName(state.cat), () => showBatches(state.cat)]], h("b", {class: "crumbnow", "aria-current": "page"}, tr("study_batch", {n: state.n + 1}))),
            h("small", {class: "qtitle"}, state.batches[state.n].title),
            progressBar(),
            h("small", {class: "qcount"}, state.i + 1 + " / " + state.run.length),
        ),
        h(
            "section",
            {class: "q"},
            h("div", {class: "qmeta"}, h("span", null, tr("study_question") + " · " + tr(card.multiple ? "study_pick_many" : "study_pick_one")), translateStrip(card)),
            h("h2", {class: "qq", id: "qtext"}, t ? t.q : card.question),
            state.tr && state.tr.state === "error" ? h("div", {class: "err aierr", role: "alert"}, state.tr.msg, " ", btn(tr("retry"), "", () => translateCard(card))) : null,
            state.tr && state.tr.state === "loading"
                ? h("div", {class: "aithink", role: "status", style: "min-height:" + state.tr.minH + "px"}, icon("spark", 30), h("span", null, tr("translating")))
                : h("div", {class: "qopts", role: "group", "aria-labelledby": "qtext"}, options),
            res
                ? h(
                      "div",
                      {class: "qres " + (res.correct ? "ok" : "bad"), role: "status"},
                      h("strong", null, tr(res.correct ? "study_right" : "study_wrong")),
                      res.explanation ? h("p", null, h("span", {class: "qlabel"}, tr("study_explanation")), h("br"), (t && t.why) || res.explanation) : null,
                      res.note_id ? noteChip(res) : null,
                  )
                : hintChip(),
            h("div", {class: "qfoot"}, prev, res ? null : btn(tr(last ? "study_finish" : "study_skip"), "ghost", () => nextCard(1)), h("span", {class: "grow"}), h("small", {class: "qkeys"}, tr(res ? "study_keys_next" : "study_keys")), res ? next : check),
        ),
    );
    if (res) next.focus(); // Enter goes on
}

document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && drawer.open && !document.querySelector("dialog[open]")) return void closeDrawer(true);
    if (/** @type {Element} */ (e.target)?.closest?.("#stdrawer")) return; // keys typed in the drawer are not the question's
    if (state.page !== "session" || !state.keys || e.ctrlKey || e.metaKey || e.altKey || e.repeat || document.querySelector("dialog[open]") || aiBlocked()) return;
    if (e.key === "Enter") {
        if (/** @type {Element} */ (document.activeElement)?.closest("button, a")) return; // it presses that button itself
        e.preventDefault();
        return void state.keys.enter();
    }
    const k = LETTERS.toLowerCase().indexOf(e.key.toLowerCase());
    const n = k >= 0 && e.key.length === 1 ? k : /^[1-6]$/.test(e.key) ? Number(e.key) - 1 : -1;
    if (n >= 0 && n < state.keys.count) {
        e.preventDefault();
        state.keys.pick(n);
    }
});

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
    if (drawer.open) {
        drawer.want = res.note_id || 0; // the note tab appears, the talk goes on
        drawDrawer();
    }
    if (state.tr && state.tr.state === "done") translateCard(card, true); // the explanation too, quietly
}

// One line of the review: how the question went, and what was right when it did not go well.
function reviewRow(/** @type {any} */ card) {
    const r = state.results.get(card.id);
    const named = (/** @type {number[]} */ at) => at.map((k) => card.options[k]).join(", ");
    const how = !r ? "s" : r.correct ? "y" : "n";
    return h(
        "li",
        {class: "rvrow " + how},
        h("span", {class: "rvic", "aria-hidden": r ? null : "true"}, r ? [icon(r.correct ? "check-circle" : "x", 16), h("span", {class: "sr"}, tr(r.correct ? "study_opt_right" : "study_opt_wrong"))] : "–"),
        h("span", {class: "rvq"}, card.question),
        h("em", {class: "rva"}, !r ? tr("study_skipped") : r.correct ? named(r.right) : tr("study_yours") + ": " + named(r.choice) + " · " + tr("study_correct_was") + ": " + named(r.right)),
    );
}

function drawSummary() {
    closeDrawer();
    state.keys = null;
    const missed = state.all.filter((c) => !c.known);
    const known = state.all.length - missed.length;
    const more = state.n + 1 < state.batches.length;
    view.replaceChildren(
        h(
            "section",
            {class: "q"},
            h(
                "div",
                {class: "sum"},
                ring(known, state.all.length, true),
                h(
                    "div",
                    {class: "sumtext"},
                    h("h2", null, tr("study_summary_h")),
                    h("p", {class: "muted"}, tr("study_summary", {known, total: state.all.length})),
                    h(
                        "div",
                        {class: "stact"},
                        missed.length ? btn(tr("study_repeat"), "primary", () => run(missed), "swap") : null,
                        more ? btn(tr("study_next"), missed.length ? "" : "primary", () => startBatch(state.n + 1), "chevron-right") : null,
                        btn(tr("study_to_batches"), "ghost", () => showBatches(state.cat), "chevron-left"),
                    ),
                ),
            ),
            h("ul", {class: "rv"}, state.run.map(reviewRow)),
        ),
    );
}

fillIcons();
setAiReady(AI_READY);
showHome();
