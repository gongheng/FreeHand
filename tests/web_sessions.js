"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const app = fs.readFileSync(process.argv[3], "utf8");
const sessionStatus = app.indexOf("const seen =");
assert.ok(sessionStatus > 0, "the session status code is not where it was");
const tick = () => new Promise((resolve) => setImmediate(resolve));

function browser(render = false) {
  const requests = [], streams = [], shown = [];
  const view = { session: null, cwd: "/work", images: [], files: [], commands: [], sidebar: null, state: null,
                 stream: null, overview: null };
  let visible = [], hash = "";
  const input = { value: "", focus() {} };
  const classList = { add() {}, remove() {}, toggle() {} };   // the page marks what just arrived, for the motion
  const node = { focus() {}, classList };
  const context = vm.createContext({
    view, input, console, setTimeout, clearTimeout, changedTimer: 0, window: {freehandAuthHeaders: () => ({})},
    authURL: (path) => `${path}?ticket=test-ticket`, scheduleAssetTicket() {},
    localStorage: { getItem() { return null; }, setItem() {} },
    $: (id) => id === "input" ? input : node,
    api(url) {
      return new Promise((resolve, reject) => requests.push({ url, resolve, reject, done: false }));
    },
    EventSource: class {
      constructor(url) { this.url = url; this.closed = false; streams.push(this); }
      close() { this.closed = true; }
      // A callback already queued by the browser can arrive after close().
      emit(event) { this.onmessage({ data: JSON.stringify(event) }); }
    },
    history: { replaceState(_a, _b, path) { hash = path; }, pushState(_a, _b, path) { hash = path; } },
    location: { pathname: "/" },
    log: { classList, replaceChildren(...nodes) { visible = nodes[0]?.children || nodes; },
           append(...nodes) { visible.push(...nodes); },
           querySelector() { return null; }, querySelectorAll() { return []; } },
    welcome: () => "welcome", drawThumbs() {}, grow() {}, setWorking() {}, closeDrawer() {}, hidePopup() {},
    markSeen() {}, drawSessions() {}, refreshChanged() {}, applyTheme() {}, drawModel() {}, drawRetry() {},
    atWork: (state) => Boolean(state && (state.busy || state.elsewhere)), URLSearchParams,
    closeBlocks() {}, endGroup() {}, foldTurn() {}, foldPart() {}, toBottom() {}, ensureLive() {}, foldLive() {},
    nearBottom: () => true, syncLatest() {}, syncOutbox() {}, removeWaiting() {}, pendingAttachments: () => [],
    add(node) { (view.replayRoot?.children || visible).push(node); return node; },
    userNode(event) { return { ...event, dataset: {}, classList }; },
    setState(state) { view.state = state; }, syncModels() {},
    setChanges(data) { view.changes = data; },
    setStopping(on) { if (view.state) view.state = { ...view.state, stopping: Boolean(on && view.state.busy) }; },
    findAgain() {},
    drawHistory(events) { visible = Array.from(events); },
    show(event) { shown.push(event); visible.push(event); if (event.state) view.state = event.state; },
    document: { querySelector() { return null; },
      createDocumentFragment: () => ({ children: [], querySelectorAll: () => [] }) },   // no menu is open over the page
    dialog: { open: false }, notice() {}, guard: (fn) => (...args) => fn(...args),
    addEventListener() {}, backlog: { at: -1 },
    // the page's motion, which this stand-in for it does without
    clipTitle: (text) => String(text || "").split("\n")[0], freshly() {}, settle: (change) => change(),
    // what an overview that is shown goes on to draw
    pickerName: () => "", loadCommands() {}, prefetchModels() {}, queueMicrotask, dispatchEvent() {}, Event: class {},
  });
  vm.runInContext(app.slice(app.indexOf("const place ="), app.indexOf("const locationBody =")), context);
  vm.runInContext(app.slice(app.indexOf("const recall ="), app.indexOf("view.folded =")), context);
  vm.runInContext(app.slice(app.indexOf("async function loadOverview("), sessionStatus), context);
  vm.runInContext(app.slice(app.indexOf("function hasDraft("), app.indexOf("// Status takes precedence")), context);
  vm.runInContext(app.slice(app.indexOf("// ---- sessions"), app.indexOf("// ---- the composer")), context);
  if (render) {
    const end = app.indexOf("// ---- state: the header");
    assert.ok(end > 0, "the end of the rendering code is not where it was");   // a slice to -1 ran the whole file
    vm.runInContext(app.slice(app.indexOf("const FOLDS_LIVE ="), end), context);
  }

  function request(url) {
    const r = requests.find((entry) => entry.url === url && !entry.done);
    assert.ok(r, `missing request: ${url}`);
    r.done = true;
    return r;
  }
  const data = (id, cwd = "/work", busy = false) => ({ state: { id, cwd, busy }, history: render ? [] : [id],
                                                       asset_ticket: "test-ticket" });
  async function answer(id, cwd = "/work", busy = false) {
    request(`/api/sessions/${id}?history=recent`).resolve(data(id, cwd, busy));
    await tick();
  }
  function greet(stream, id, busy = false) {
    stream.emit({ type: "hello", state: { id, cwd: "/work", busy } });
  }
  async function open(id, busy = false) {
    const pending = context.openSession(id);
    await answer(id, "/work", busy);
    greet(streams.at(-1), id, busy);
    await pending;
    return streams.at(-1);
  }
  return { context, view, requests, streams, shown, request, answer, greet, open, data,
           visible: () => visible, users: () => visible.filter((node) => node.type === "user"), hash: () => hash };
}

const cases = {
  async status_order() {
    const context = vm.createContext({
      localStorage: { getItem() { return null; }, setItem() {} },
      view: { session: null }, document: { hidden: false },
      drafts: { draft: "unfinished", working2: "next turn", fresh: "follow up", spaces: "   " },
      draftImages: { image: [{}] }, draftFiles: { file: [{}] },
    });
    vm.runInContext(app.slice(sessionStatus, app.indexOf("function sessionRow(")), context);
    vm.runInContext(`
      const rows = ["quiet", "draft", "working1", "fresh", "spaces", "working2", "image", "file", "new"]
        .map((id) => ({ id, updated: 100, busy: id.startsWith("working") }));
      seen.fresh = 0;
      const ids = () => orderSessions(rows).map((s) => s.id).join(",");
    `, context);
    const ids = () => vm.runInContext("ids()", context);
    assert.equal(ids(), "working1,working2,fresh,draft,image,file,quiet,spaces,new");
    // Sorting is a view operation, not a mutation of the overview returned by the server.
    assert.equal(vm.runInContext("rows[0].id", context), "quiet");
    vm.runInContext('rows[2].busy = false; seen.working1 = 0', context);
    assert.equal(ids(), "working2,working1,fresh,draft,image,file,quiet,spaces,new");
    vm.runInContext('markSeen("working1", 100)', context);
    assert.equal(ids(), "working2,fresh,draft,image,file,quiet,working1,spaces,new");
    vm.runInContext('view.session = "fresh"', context);
    assert.equal(ids(), "working2,draft,fresh,image,file,quiet,working1,spaces,new");
    vm.runInContext('document.hidden = true', context);
    assert.equal(ids(), "working2,fresh,draft,image,file,quiet,working1,spaces,new");
    vm.runInContext('rows[0].pinned = true; rows[7].pinned = true', context);
    assert.equal(ids(), "working2,fresh,file,draft,image,quiet,working1,spaces,new");
    vm.runInContext('rows[2].busy = true', context);
    assert.equal(ids(), "working1,working2,fresh,file,draft,image,quiet,spaces,new");
  },
  async startup_navigation() {
    const b = browser();
    b.context.location.hash = "";
    let overview;
    Object.assign(b.context, {desktop: null, loadOverview: () => new Promise(resolve => { overview = resolve; }),
      withCwd: (path) => path,
      setInterval() {}});
    const startup = vm.runInContext(app.slice(app.indexOf("(async function start()")), b.context);
    await tick();
    const opening = b.context.openSession("A");
    overview();
    await tick();
    b.request("/api/settings").resolve({values: {}});
    await startup;
    await b.answer("A");
    assert.equal(b.streams.length, 1, "startup must not cancel the conversation the person is opening");
    b.greet(b.streams[0], "A");
    assert.equal(await opening, true);
    assert.equal(b.view.session, "A");
    assert.equal(b.visible().length, 2);
    assert.equal(b.visible()[0], "A");
    assert.equal(b.visible()[1].type, "hello");
  },
  async startup_menu() {
    const b = browser();
    b.context.location.hash = "";
    let dismissed = 0;
    Object.assign(b.context, {desktop: null, loadOverview: async () => {}, withCwd: (path) => path,
      setInterval() {}, hidePopup() { dismissed += 1; }});
    const startup = vm.runInContext(app.slice(app.indexOf("(async function start()")), b.context);
    await tick();
    // The model chip is visible after the overview; settings may still be loading when it is opened.
    dismissed = 0;
    b.context.input.value = "half a message";
    b.request("/api/settings").resolve({values: {}});
    await startup;
    assert.equal(dismissed, 0, "finishing settings must not dismiss a menu opened after the page was ready");
    assert.equal(b.context.input.value, "half a message");
  },
  async parallel_user_echo() {
    const b = browser(true);
    const first = b.context.openSession("A");
    const second = b.context.openSession("A");
    await b.answer("A");
    await b.answer("A");
    for (const stream of b.streams) b.greet(stream, "A");
    await Promise.all([first, second]);
    // One backend event is broadcast once to each connection that the page left open.
    const message = { type: "user", text: "Show me directly.", n: 1, seq: 10 };
    for (const stream of b.streams.filter((s) => !s.closed)) stream.emit(message);
    assert.equal(b.users().length, 1);
    assert.equal(b.streams.filter((s) => !s.closed).length, 1);
  },
  async duplicate_user_event() {
    const b = browser(true);
    const stream = await b.open("A");
    const message = { type: "user", text: "Show me directly.", n: 0, seq: 10 };
    stream.emit(message);
    stream.emit(message);
    assert.equal(b.users().length, 1, "one message delivered twice must produce one bubble");
    stream.emit({ ...message, n: 1, seq: 11 });
    assert.equal(b.users().length, 2, "sending identical text in another turn is a distinct message");
    const queued = { type: "user", text: message.text, queued: true, seq: 12 };
    stream.emit(queued);
    stream.emit(queued);
    assert.equal(b.users().length, 3, "a repeated queued-message event must not add another bubble");
    stream.emit({ ...queued, seq: 13 });
    assert.equal(b.users().length, 4, "two queued messages with identical text must both be kept");
  },
  async user_history_overlap() {
    const b = browser(true);
    const message = { type: "user", text: "Show me directly.", n: 0 };
    const pending = b.context.openSession("A");
    b.request("/api/sessions/A?history=recent").resolve({ ...b.data("A"), history: [message] });
    await tick();
    const stream = b.streams.at(-1);
    b.greet(stream, "A");
    await pending;
    stream.emit({ ...message, seq: 10 });
    assert.equal(b.users().length, 1, "history and the live echo must share one bubble");
    stream.emit({ ...message, n: 1, seq: 11 });
    assert.equal(b.users().length, 2);
    b.context.drawHistory([message]);
    stream.emit({ ...message, n: 1, seq: 12 });
    assert.equal(b.users().length, 2, "rewinding must allow the new message at that turn index");
    const next = await b.open("B");
    next.emit({ ...message, seq: 10 });
    assert.equal(b.users().length, 1, "message identities belong to their own session");
  },
  async history_race() {
    const b = browser();
    const first = b.context.openSession("A");
    const second = b.context.openSession("B");
    await b.answer("B");
    b.greet(b.streams.at(-1), "B");
    await second;
    await b.answer("A");
    assert.equal(b.view.session, "B", "late history must not replace the chosen session");
    assert.equal(b.hash(), "#B");
    assert.equal(b.visible()[0], "B");
    assert.equal(b.streams.length, 1, "late history must not attach an orphan event stream");
    await first;
  },
  async overview_order() {
    // #1083: on a slow machine requests for the overview overlap, and the first to answer has the new session
    const b = browser();
    const answer = (id) => ({ cwd: "/work", projects: [{ path: "/work", sessions: [{ id }] }] });
    const top = () => b.view.overview?.projects[0].sessions[0].id;
    const asked = () => b.requests.filter((r) => r.url === "/api/state?cwd=%2Fwork");
    const sent = b.context.loadOverview(), relisted = b.context.loadOverview();
    asked()[0].resolve(answer("accepted"));
    await sent;
    assert.equal(top(), "accepted", "an answer on its way when the page asked again must still be shown");
    asked()[1].resolve(answer("on disk"));
    await relisted;
    assert.equal(top(), "on disk");
    const early = b.context.loadOverview(), late = b.context.loadOverview();
    asked()[3].resolve(answer("newest"));
    await late;
    asked()[2].resolve(answer("older"));
    await early;
    assert.equal(top(), "newest", "an answer older than the one shown must not replace it");
    const left = b.context.loadOverview(), moved = b.context.loadOverview("/other");
    asked()[4].resolve(answer("left"));
    await left;
    assert.equal(top(), "newest", "an answer about a folder the page has left must not be shown");
    b.request("/api/state?cwd=%2Fother").resolve({ cwd: "/other", projects: [] });
    await moved;
    assert.equal(b.view.cwd, "/other");
  },
  async overview_poll() {
    // a timer that asks every three seconds must not pile requests onto a server that takes longer to answer
    const b = browser();
    const asked = () => b.requests.filter((r) => r.url.startsWith("/api/state")).length;
    const pending = b.context.loadOverview();
    b.context.pollOverview();
    assert.equal(asked(), 1, "the timer must not ask again while an answer is on its way");
    b.requests[0].resolve({ cwd: "/work", projects: [] });
    await pending;
    b.context.pollOverview();
    assert.equal(asked(), 2, "the timer asks again once the answer has arrived");
    b.requests[1].reject(new Error("gone"));
    await tick();
    b.context.pollOverview();
    assert.equal(asked(), 3, "a request that failed is not waited for");
    b.context.pollOverview();
    assert.equal(asked(), 3);
    const start = Date.now();
    vm.runInContext(`Date.now = () => ${start + 31000}`, b.context);
    b.context.pollOverview();
    assert.equal(asked(), 4, "an answer that never comes must not stop the timer for good");
    // the third request is never answered: the timer must not go on waiting for it once a later one has been
    b.requests[3].resolve({ cwd: "/work", projects: [], theme: "later" });
    await tick();
    vm.runInContext(`Date.now = () => ${start + 34000}`, b.context);
    b.context.pollOverview();
    assert.equal(asked(), 5, "one request that hangs must not slow every later tick down to its wait");
    b.context.pollOverview();
    assert.equal(asked(), 5, "the request just made is waited for like any other");
    b.requests[2].resolve({ cwd: "/work", projects: [], theme: "hung" });
    await tick();
    assert.equal(b.view.overview.theme, "later", "the answer that came at last must not replace a later one");
    b.context.pollOverview();
    assert.equal(asked(), 5, "nor does it end the wait for the request after it");
  },
  async project_race() {
    const b = browser();
    const first = b.context.openSession("A");
    await b.answer("A", "/other");
    await b.open("B");
    b.request("/api/state?cwd=%2Fother").resolve({ cwd: "/other" });
    await tick();
    assert.equal(b.view.cwd, "/work", "a stale project lookup must not move the sidebar");
    assert.equal(b.streams.length, 1, "a lookup completed after switching must not attach A's stream");
    assert.equal(b.view.session, "B");
    await first;
  },
  async same_session_race() {
    const b = browser();
    const first = b.context.openSession("A");
    const older = b.request("/api/sessions/A?history=recent");
    await b.open("A");
    older.resolve(b.data("A", "/work", true));
    await tick();
    assert.equal(b.view.state.busy, false, "an older load of the same session must not revive its busy state");
    assert.equal(b.streams.length, 1);
    await first;
  },
  async stale_events() {
    const b = browser();
    const old = await b.open("A", true);
    let refreshed = false;
    b.context.changedTimer = setTimeout(() => { refreshed = true; }, 0);
    const pending = b.context.openSession("B");
    await new Promise((resolve) => setTimeout(resolve, 0));
    assert.equal(refreshed, false, "switching must cancel A's pending changes refresh before B loads");
    old.emit({ type: "tool_start", args: { command: "from A while B loads" } });
    assert.equal(b.shown.length, 1, "old events must be ignored as soon as switching starts");
    await b.answer("B");
    b.greet(b.streams.at(-1), "B");
    await pending;
    const count = b.shown.length;
    for (const event of [
      { type: "tool_start", args: { command: "from A" } },
      { type: "context_edit", state: { id: "A", busy: true } },
      { type: "idle", state: { id: "A", busy: false } },
      { type: "hello", state: { id: "A", busy: true } },
    ]) old.emit(event);
    assert.equal(b.shown.length, count, "A's commands and state must never enter B's conversation");
    assert.equal(b.view.state.id, "B");
    // (the slash commands of a session opened are asked for alongside it)
    assert.equal(b.requests.filter((r) => !r.url.startsWith("/api/commands")).length, 2,
                 "an old reconnect must not reopen A");
    assert.equal(old.closed, true);
  },
  async clear_history() {
    const b = browser();
    const pending = b.context.openSession("A");
    b.context.clearSession();
    await b.answer("A");
    assert.equal(b.view.session, null, "late history must not replace the new-session screen");
    assert.equal(b.visible()[0], "welcome");
    assert.equal(b.streams.length, 0);
    await pending;
  },
  async clear_stream() {
    const b = browser();
    let settled = false;
    const pending = b.context.openSession("A").then(() => { settled = true; });
    await b.answer("A");
    const old = b.streams.at(-1);
    b.context.clearSession();
    await tick();
    assert.equal(settled, true, "leaving before hello must release callers waiting for the stream");
    old.emit({ type: "hello", state: { id: "A", busy: true } });
    assert.equal(b.view.state, null);
    assert.equal(b.shown.length, 0);
    assert.equal(old.closed, true);
    await pending;
  },
  async stale_failure() {
    const b = browser();
    let failure = null;
    const pending = b.context.openSession("A").catch((err) => { failure = err; });
    await b.open("B");
    b.request("/api/sessions/A?history=recent").reject(new Error("A no longer exists"));
    await pending;
    assert.equal(failure, null, "an obsolete request must not show an error over the current session");
    assert.equal(b.view.session, "B");
  },
  async reconnect() {
    const b = browser();
    const old = await b.open("A", true);
    b.greet(old, "A", true);
    await b.answer("A");
    assert.equal(old.closed, true);
    assert.equal(b.streams.length, 2);
    const current = b.streams.at(-1);
    b.greet(current, "A");
    await tick();
    current.emit({ type: "assistant", text: "finished while disconnected" });
    assert.equal(b.view.state.busy, false);
    assert.equal(b.visible().at(-1).text, "finished while disconnected");
    assert.equal(b.streams.filter((s) => !s.closed).length, 1);
  },
  async stopping_feedback() {
    const b = browser(true);
    const stream = await b.open("A", true);
    assert.equal(b.view.state.busy, true);
    stream.emit({ type: "stopping" });
    assert.equal(b.view.state.stopping, true, "stopping event must mark state as stopping immediately");
    stream.emit({ type: "idle", state: { id: "A", cwd: "/work", busy: false, stopping: false } });
    assert.equal(b.view.state.busy, false);
    assert.equal(b.view.state.stopping, false);
  },
};

cases[process.argv[2]]().then(() => console.log("ok"))
  .catch((err) => { console.error(err); process.exitCode = 1; });
