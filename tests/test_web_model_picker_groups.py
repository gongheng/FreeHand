"""Browse one connection at a time; only a model pick changes the default. Search spans connections
on a new conversation, but an existing conversation never switches services."""
from __future__ import annotations

import json
import threading
import time

from freehand import ui
import test_connections as connections
import test_web_e2e as e2e
import test_web_model_picker as mp
import test_workbench as wb
from test_web_layout import click_control, press_enter
from test_web_workbench import start

client = wb.client
chrome_page = e2e.chrome_page
CLAUDE, DEEPSEEK = mp.CLAUDE, mp.DEEPSEEK
A_BASE, B_BASE = "https://a.example/v1", "https://b.example/v1"
C_BASE = "https://c.example/v1"
GEMINI = ["gemini-flash", "gemini-pro"]
ROWS = "[...document.querySelectorAll('.model-list button')].map(b => b.title)"
CURRENT = "document.querySelector('.model-list button.current')"
SWITCH = "document.querySelector('.picker-switch:not([hidden])')"
ITEMS = "[...document.querySelectorAll('.picker-item .picker-label')].map(b => b.textContent)"
CHIP = "document.getElementById('model').title.split('\\n')[0]"


def services(client, monkeypatch):
    """mp.services' A (default) and B, plus a third connection C with a list of its own. A fresh home also has
    the legacy "current" profile, which no key is saved for in these fixtures."""
    a, b = mp.services(client, monkeypatch)
    c = connections.add(client, "C", {"provider": "openai-chat", "api_base": C_BASE, "model": GEMINI[0],
                                      "auth": "none"})
    monkeypatch.setattr(ui, "models_now", lambda cfg: {A_BASE: [CLAUDE, "shared"],
                                                       B_BASE: [*DEEPSEEK, "shared"],
                                                       C_BASE: [*GEMINI, "shared"]}[cfg["api_base"]])
    return a, b, c


def gate_models(monkeypatch, slow_base):
    """Discovery of *slow_base* waits on the returned Event; the others answer at once."""
    gate = threading.Event()
    lists = ui.models_now

    def models(cfg, *args, **kwargs):
        if cfg.get("api_base") == slow_base:
            gate.wait(30)
        return list(lists(cfg))

    monkeypatch.setattr(ui, "models_now", models)
    monkeypatch.setattr(ui, "list_models", models)
    return gate


def new_page(page):
    page.eval("newConversation()")
    page.wait_for("!view.session && Boolean(view.overview)")


def open_picker(page):
    assert mp.picker(page) == [CLAUDE, "shared"]
    page.wait_for(f"Boolean({SWITCH})")


def browse(page, connection):
    page.eval(f"{SWITCH}.click()")
    page.eval(f"[...document.querySelectorAll('.picker-item')]"
              f".find(b => b.dataset.connection === {connection!r}).click()")


def search(page, text):
    page.eval(f"{{ const field = document.querySelector('.pop.models input'); field.value = {text!r}; "
              "field.dispatchEvent(new Event('input')); field.focus(); }")


def option(connection, name):
    return ("[...document.querySelectorAll('.model-list button')]"
            f".find(b => b.dataset.connection === {connection!r} && b.title === {name!r})")


def choose_group(page, connection, model):
    browse(page, connection)
    page.wait_for(f"Boolean({option(connection, model)})")
    page.eval(f"{option(connection, model)}.click()")
    page.wait_for(f"pickerConnection() === {connection!r} && {CURRENT}?.title === {model!r}")


def clean(page):
    assert not page.exceptions, page.exceptions
    assert not page.console_errors, page.console_errors


def test_switcher_only_on_new_conversations_and_other_lists_load_on_demand(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    assert mp.picker(page) == [CLAUDE, "shared"]
    assert not page.eval(SWITCH)
    assert page.eval("document.querySelector('.pop.models input').getAttribute('aria-controls')") == "model-list"
    new_page(page)
    page.eval("window.realFetch = fetch; window.requests = []; fetch = (url, opts) => {"
              " if (String(url).includes('/models?connection=')) requests.push(url); return realFetch(url, opts); }")
    open_picker(page)
    page.eval(f"{SWITCH}.click()")
    assert page.eval(ITEMS) == ["A", "OpenAI", "B", "C"]
    assert page.eval("requests") == []
    assert page.eval("document.querySelector('.picker-item[aria-checked=true]').textContent") == "ADefault"
    assert page.eval("document.querySelector('.picker-item[data-connection=current] .picker-note').textContent") == \
        "Sign in"
    e2e._press(page, "Escape", 27)
    assert page.eval(f"document.activeElement === {SWITCH} && {SWITCH}.getAttribute('aria-expanded') === 'false'")
    browse(page, b)
    page.wait_for(f"{ROWS}.length === 3")
    assert page.eval(ROWS) == [*DEEPSEEK, "shared"]
    assert page.eval("requests.length") == 1 and b in page.eval("requests[0]")
    page.eval("closeMenus(); fetch = realFetch")
    for key in (b, c, "current"):
        assert connections.post(client, operation="delete", id=key, confirm=True)[0] == 200
    page.eval("loadOverview()")
    assert mp.picker(page) == [CLAUDE, "shared"]
    time.sleep(0.3)
    assert not page.eval(SWITCH)
    clean(page)


def test_search_crosses_connections_and_clearing_it_restores_the_browsed_list(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    browse(page, b)
    search(page, "gemini")
    page.wait_for(f"{ROWS}.length === 2")
    assert page.eval(ROWS) == GEMINI
    assert page.eval(f"{SWITCH}.textContent") == "All connections"
    assert page.eval("document.querySelector('.model-list .source').textContent") == "C"
    search(page, "")
    page.wait_for(f"{ROWS}.length === 3")
    assert page.eval(ROWS) == [*DEEPSEEK, "shared"] and page.eval(f"{SWITCH}.textContent") == "B"
    assert wb.get(client, "connections")[1]["active"] == a
    search(page, "gemini")
    e2e._press(page, "ArrowDown", 40)
    e2e._press(page, "Enter", 13)
    page.wait_for(f"modelNow() === {GEMINI[1]!r} && !document.querySelector('.pop.models')")
    assert wb.get(client, "connections")[1]["active"] == c
    clean(page)


def test_clicking_a_groups_row_activates_that_connection_for_the_first_message(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    page.eval("chooseNext('reasoning_effort', 'high')")
    choose_group(page, b, DEEPSEEK[1])
    assert page.eval(CHIP) == DEEPSEEK[1]               # the chip shows the picked model at once
    assert page.eval("effortNow()") == "high"           # the effort pick is kept
    toasts = page.eval("[...document.querySelectorAll('.toast')].map((t) => t.textContent)")
    assert f"New conversations will use B with {DEEPSEEK[1]}" in toasts
    assert wb.get(client, "connections")[1]["active"] == b
    page.eval("ensureSession()")
    cfg = client.hub.controller(page.eval("view.session")).agent.cfg
    assert cfg["connection_id"] == b and cfg["api_base"] == B_BASE and cfg["model"] == DEEPSEEK[1]
    assert cfg["provider"] == "openai-chat" and cfg["reasoning_effort"] == "high"
    assert page.eval("view.state.model_calls") == 0
    clean(page)


def test_enter_on_a_group_row_switches_connections_too(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    page.eval(f"{SWITCH}.click()")
    e2e._press(page, "ArrowDown", 40)
    e2e._press(page, "ArrowDown", 40)
    assert page.eval("document.activeElement.dataset.connection") == b
    press_enter(page)
    page.wait_for(f"{ROWS}.length === 3")
    assert page.eval(ON) == {"title": DEEPSEEK[0], "connection": b}
    e2e._press(page, "Enter", 13)
    page.wait_for(f"modelNow() === {json.dumps(DEEPSEEK[0])} && !document.querySelector('.pop.models')")
    assert wb.get(client, "connections")[1]["active"] == b
    assert page.eval(CHIP) == DEEPSEEK[0]
    page.eval("ensureSession()")
    cfg = client.hub.controller(page.eval("view.session")).agent.cfg
    assert cfg["connection_id"] == b and cfg["model"] == DEEPSEEK[0] and cfg["api_base"] == B_BASE
    assert page.eval("view.state.model_calls") == 0
    clean(page)


def test_a_shared_model_is_marked_current_only_in_the_default_list(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    page.eval("chooseNext('model', 'shared')")
    search(page, "shared")
    page.wait_for(f"{ROWS}.length === 3")
    assert page.eval("document.querySelectorAll('.model-list button.current').length") == 1
    assert page.eval(f"{CURRENT}.dataset.connection") == a
    assert page.eval(f"{option(b, 'shared')}.getAttribute('aria-selected')") == "false"
    page.eval(f"{option(b, 'shared')}.querySelector('.star').click()")
    assert page.eval(f"modelFavorites({b!r})") == ["shared"] and page.eval("modelFavorites()") == []
    assert not page.eval(f"{option(a, 'shared')}.querySelector('.star.on')")
    page.eval(f"{option(b, 'shared')}.click()")
    page.wait_for(f"{CURRENT}?.dataset.connection === {b!r}")
    assert page.eval("document.querySelector('.pop.models input').value") == "shared"
    assert page.eval("document.querySelectorAll('.model-list [aria-selected=true]').length") == 1
    search(page, "")
    assert page.eval(ROWS) == ["shared", *DEEPSEEK]
    assert page.eval(mp.HEADINGS) == ["Favorites", "All models"]
    choose_group(page, a, CLAUDE)
    assert page.eval(ROWS) == [CLAUDE, "shared"]
    clean(page)


def test_favorites_only_no_recent_read_write_or_reordering(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    page.eval(f"keep('freehand.favoritesByConnection', {{{b!r}: ['shared']}});"
              f"keep('freehand.recentByConnection', {{{b!r}: [{DEEPSEEK[1]!r}]}})")
    new_page(page)
    open_picker(page)
    assert page.eval(mp.HEADINGS) == []
    browse(page, b)
    page.wait_for(f"{ROWS}.length === 3")
    assert page.eval(ROWS) == ["shared", *DEEPSEEK]
    page.eval("document.querySelector('.model-list .star.on').click()")
    assert page.eval(ROWS) == [*DEEPSEEK, "shared"] and page.eval(mp.HEADINGS) == []
    page.eval(f"{option(b, DEEPSEEK[0])}.click()")
    page.wait_for(f"{CURRENT}?.dataset.connection === {b!r}")
    assert page.eval("recall('freehand.recentByConnection')") == {b: [DEEPSEEK[1]]}
    assert mp.picker(page) == [*DEEPSEEK, "shared"]
    clean(page)


def test_slow_discovery_on_one_connection_does_not_replace_another_list(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    gate = gate_models(monkeypatch, B_BASE)
    try:
        start(page, client, wb.create(client))
        new_page(page)
        open_picker(page)
        browse(page, b)
        assert page.eval("document.querySelector('.model-list p').textContent") == "Loading models…"
        browse(page, c)
        page.wait_for(f"{ROWS}.length === 3")
        assert page.eval(ROWS) == [*GEMINI, "shared"]
        gate.set()
        search(page, "shared")
        page.wait_for(f"{ROWS}.length === 3")
        search(page, "")
        assert page.eval(ROWS) == [*GEMINI, "shared"]
    finally:
        gate.set()
    clean(page)


def test_a_late_answer_is_not_drawn_into_a_reopened_panel(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    page.eval("window.realFetch = window.fetch; window.requests = []; "
              "fetch = (url, opts) => String(url).includes('/models?connection=') "
              "? new Promise(resolve => requests.push(resolve)) : realFetch(url, opts)")
    for count in (1, 2):
        open_picker(page)
        browse(page, b)
        page.wait_for(f"requests.length === {count}")
    page.eval("requests[1](new Response(JSON.stringify({models: ['fresh']})))")
    page.wait_for(f"{ROWS}[0] === 'fresh'")
    page.eval("requests[0](new Response(JSON.stringify({models: ['stale']})))")
    time.sleep(0.2)
    assert page.eval(ROWS) == ["fresh"]
    page.eval("fetch = realFetch")
    clean(page)


def test_a_failing_connection_shows_its_error_inline_and_the_rest_still_work(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    lists = ui.models_now

    def models(cfg, *args, **kwargs):
        if cfg.get("api_base") == C_BASE:
            raise LookupError("No discovery on this fixture")
        return list(lists(cfg))

    monkeypatch.setattr(ui, "models_now", models)
    monkeypatch.setattr(ui, "list_models", models)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    browse(page, c)
    page.wait_for("document.querySelector('.model-list p')?.textContent.includes('Credentials')")
    assert page.eval(ROWS) == []
    assert page.eval("document.querySelector('.model-list p').textContent") == \
        "Credentials are unavailable. Check the key variable or sign in again."
    choose_group(page, b, DEEPSEEK[0])              # the panel and the other groups keep working
    assert wb.get(client, "connections")[1]["active"] == b
    clean(page)


def test_a_connection_without_a_default_model_saves_the_pick_and_activates(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    d = connections.add(client, "D", {"provider": "openai-chat", "api_base": "https://d.example/v1",
                                      "auth": "none"})
    lists = ui.models_now

    def models(cfg, *args, **kwargs):
        return list(lists(cfg)) if cfg["api_base"] != "https://d.example/v1" else ["d-one", "d-two"]

    monkeypatch.setattr(ui, "models_now", models)
    monkeypatch.setattr(ui, "list_models", models)
    assert connections.post(client, operation="activate", id=d)[0] == 400     # no default model yet
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    choose_group(page, d, "d-two")
    toasts = page.eval("[...document.querySelectorAll('.toast')].map((t) => t.textContent)")
    assert any("Saved d-two as D's default" in t and "new conversations will use D" in t for t in toasts)
    assert wb.get(client, "connections")[1]["active"] == d
    assert page.eval(CHIP) == "d-two"
    page.eval("ensureSession()")
    cfg = client.hub.controller(page.eval("view.session")).agent.cfg
    assert cfg["connection_id"] == d and cfg["model"] == "d-two"
    assert cfg["api_base"] == "https://d.example/v1" and page.eval("view.state.model_calls") == 0
    clean(page)


def test_a_typed_custom_name_still_applies_to_the_default_connection(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    page.eval("document.querySelector('.pop.models input').focus()")
    page.call("Input.insertText", {"text": "typed-private"})
    page.wait_for("document.querySelector('.model-list button .name')?.textContent === 'Use “typed-private”'")
    e2e._press(page, "Enter", 13)
    page.wait_for("modelNow() === 'typed-private' && !document.querySelector('.pop.models')")
    assert wb.get(client, "connections")[1]["active"] == a          # the default connection is unchanged
    page.eval("ensureSession()")
    cfg = client.hub.controller(page.eval("view.session")).agent.cfg
    assert cfg["connection_id"] == a and cfg["model"] == "typed-private"
    assert page.eval("view.state.model_calls") == 0
    clean(page)


def test_settings_changes_show_up_when_the_panel_is_opened_again(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    # A's saved key variable (mutate gives custom connections their own), so its group lists models once not default
    monkeypatch.setenv(f"FREEHAND_CONNECTION_{a.upper()}_API_KEY", "fake-env")
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    page.eval("closeMenus()")
    assert connections.post(client, id=c, name="Gamma", config={"provider": "openai-chat", "api_base": C_BASE,
                            "auth": "none", "model": GEMINI[0]})[0] == 200    # renamed in Settings
    assert connections.post(client, operation="delete", id=b, confirm=True)[0] == 200    # deleted in Settings
    page.eval("loadOverview()")
    open_picker(page)
    page.eval(f"{SWITCH}.click()")
    assert page.eval(ITEMS) == ["A", "OpenAI", "Gamma"]
    page.eval("closeMenus()")
    assert connections.post(client, operation="activate", id=c)[0] == 200    # the default changed elsewhere
    page.eval("loadOverview()")
    assert mp.picker(page) == [*GEMINI, "shared"]
    page.wait_for(f"Boolean({SWITCH})")
    browse(page, a)
    page.wait_for(f"{ROWS}.length === 2")
    assert page.eval(ROWS) == [CLAUDE, "shared"]
    clean(page)


def test_enter_right_after_opening_cannot_switch_from_a_namesake_group_row(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    # the default connection does not list its current model (typed earlier); B's group lists the same id
    monkeypatch.setattr(ui, "models_now", lambda cfg: {A_BASE: [CLAUDE, "shared"],
                                                       B_BASE: [*DEEPSEEK, "shared", "custom-x"],
                                                       C_BASE: [*GEMINI, "shared"]}[cfg["api_base"]])
    start(page, client, wb.create(client))
    new_page(page)
    page.eval("chooseNext('model', 'custom-x')")
    assert page.eval("modelNow()") == "custom-x"
    page.eval("window.realApi = api; window.connectionCalls = []; "
              "api = (u, b) => (u === '/api/workbench/connection' && connectionCalls.push(b), realApi(u, b))")
    assert mp.picker(page) == [CLAUDE, "shared"]
    page.wait_for(f"Boolean({SWITCH})")
    # the initial highlight is a row of the default list, never B's namesake group row
    assert page.eval("document.querySelector('.model-list button.on')?.title") == CLAUDE
    e2e._press(page, "Enter", 13)
    page.wait_for(f"modelNow() === {json.dumps(CLAUDE)} && !document.querySelector('.pop.models')")
    assert page.eval("connectionCalls") == []          # no activation request: the connection did not switch
    assert wb.get(client, "connections")[1]["active"] == a
    toasts = page.eval("[...document.querySelectorAll('.toast')].map((t) => t.textContent)")
    assert f"Model: {CLAUDE}, for this new session" in toasts
    page.eval("api = realApi")
    clean(page)


def test_a_star_click_in_a_group_rehighlights_that_groups_row(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    search(page, "shared")
    page.wait_for(f"{ROWS}.length === 3")
    for cid in (c, a):
        page.eval(f"{option(cid, 'shared')}.querySelector('.star').click()")
        assert page.eval(ON) == {"title": "shared", "connection": cid}
        assert page.eval(f"modelFavorites({cid!r})") == ["shared"]
    assert page.eval(f"modelFavorites({b!r})") == []
    clean(page)


def test_the_grouped_panel_in_chinese_shows_no_untranslated_chrome(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    d = connections.add(client, "D", {"provider": "openai-chat", "api_base": "https://d.example/v1",
                                      "auth": "none"})
    lists = ui.models_now

    def models(cfg, *args, **kwargs):
        return list(lists(cfg)) if cfg["api_base"] != "https://d.example/v1" else ["d-one", "d-two"]

    monkeypatch.setattr(ui, "models_now", models)
    monkeypatch.setattr(ui, "list_models", models)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    page.eval("freehandLanguage('zh')")
    page.eval(f"{SWITCH}.click()")
    page.wait_for("document.querySelector('.picker-manage').textContent === '管理连接'")
    assert page.eval("document.querySelector('.picker-item .picker-note').textContent") == "默认"
    assert page.eval("document.querySelector('.pop.models input').placeholder") == "搜索模型、连接或来源"
    assert page.eval("document.querySelector('.model-list').getAttribute('aria-label')") == "模型"
    e2e._press(page, "Escape", 27)
    choose_group(page, b, DEEPSEEK[1])
    page.wait_for("[...document.querySelectorAll('.toast')].some((t) => "
                  f"t.textContent.includes('新会话将使用 B 的 {DEEPSEEK[1]}'))")
    choose_group(page, d, "d-two")
    page.wait_for("[...document.querySelectorAll('.toast')].some((t) => "
                  "t.textContent.includes('d-two 已保存为 D 的默认模型；新会话将使用 D'))")
    assert wb.get(client, "connections")[1]["active"] == d
    clean(page)


ON = ("(() => { const b = document.querySelector('.pop.models button.on');"
      " return b && {title: b.title, connection: b.dataset.connection || null}; })()")


def test_picking_after_an_edit_elsewhere_does_not_overwrite_it(client, chrome_page, monkeypatch):
    # the save-and-activate path must set only the model on the stored profile: edits made in another window
    # after the panel opened (name, address, processing tier) survive the pick
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    d = connections.add(client, "D", {"provider": "openai-chat", "api_base": "https://d.example/v1",
                                      "auth": "none"})
    lists = ui.models_now

    def models(cfg, *args, **kwargs):
        return ["d-one", "d-two"] if cfg["api_base"] == "https://d.example/v1" else list(lists(cfg))

    monkeypatch.setattr(ui, "models_now", models)
    monkeypatch.setattr(ui, "list_models", models)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    browse(page, d)
    page.wait_for(f"Boolean({option(d, 'd-two')})")
    # another window's Settings: D renamed, moved, given a processing tier; still no model
    edited = {"provider": "openai-chat", "api_base": "https://d2.example/v1", "auth": "none",
              "service_tier": "flex"}
    assert connections.post(client, id=d, name="D moved", config=edited)[0] == 200
    page.eval(f"{option(d, 'd-two')}.click()")
    page.wait_for(f"pickerConnection() === {d!r} && modelNow() === 'd-two'")
    item = next(i for i in connections.state(client)["items"] if i["id"] == d)
    assert item["name"] == "D moved" and item["config"]["api_base"] == "https://d2.example/v1"
    assert item["config"].get("service_tier") == "flex" and item["config"].get("model") == "d-two"
    assert connections.state(client)["active"] == d
    toasts = page.eval("[...document.querySelectorAll('.toast')].map((t) => t.textContent)")
    assert any("Saved d-two as D's default" in t and "new conversations will use D" in t for t in toasts)
    clean(page)


def test_an_overview_reload_during_the_pick_keeps_the_picked_model(client, chrome_page, monkeypatch):
    # the sidebar polls /api/state while the pick's own reload is in flight; the picked model must take the
    # scope of the pick's answer, not of view.overview (which the poll may supersede)
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    page.eval("window.realApi = api; window.polled = false; api = (u, b) => {"
              " const p = realApi(u, b);"
              " if (!u.startsWith('/api/state')) return p;"
              " if (window.armed && !window.polled) { window.polled = true; setTimeout(() => loadOverview(), 20); }"
              " return p.then((x) => new Promise((r) => setTimeout(() => r(x), 200))); }; window.armed = true;")
    choose_group(page, b, DEEPSEEK[1])
    assert page.eval("window.polled")
    time.sleep(1.0)
    assert page.eval(CHIP) == DEEPSEEK[1]
    page.eval("api = realApi")
    page.eval("ensureSession()")
    cfg = client.hub.controller(page.eval("view.session")).agent.cfg
    assert cfg["connection_id"] == b and cfg["model"] == DEEPSEEK[1]
    clean(page)


def test_a_slow_default_connection_does_not_hold_back_the_groups(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    gate = gate_models(monkeypatch, A_BASE)
    try:
        start(page, client, wb.create(client))
        new_page(page)
        page.eval("closeMenus(); pickModelAndEffort()")
        page.wait_for(f"Boolean({SWITCH})")
        assert page.eval("document.querySelector('.model-list p')?.textContent") == "Loading models…"
        browse(page, c)
        page.wait_for(f"{ROWS}.length === 3")
        assert page.eval(ROWS) == [*GEMINI, "shared"]
        gate.set()
        page.wait_for("!view.modelsLoading")
        assert page.eval(ROWS) == [*GEMINI, "shared"]
        assert mp.picker(page) == [CLAUDE, "shared"]
    finally:
        gate.set()
    clean(page)


def test_a_late_group_answer_keeps_the_keyboard_highlight(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    gate = gate_models(monkeypatch, B_BASE)
    try:
        start(page, client, wb.create(client))
        new_page(page)
        open_picker(page)
        search(page, "shared")
        page.wait_for(f"{ROWS}.length === 2")
        e2e._press(page, "ArrowDown", 40)
        moved_to = page.eval(ON)
        assert moved_to == {"title": "shared", "connection": c}
        gate.set()
        page.wait_for(f"{ROWS}.length === 3")
        assert page.eval(ON) == moved_to               # B's answer did not move the highlight
        e2e._press(page, "Enter", 13)
        page.wait_for("modelNow() === 'shared' && !document.querySelector('.pop.models')")
        assert wb.get(client, "connections")[1]["active"] == c
    finally:
        gate.set()
    clean(page)


def click_at(page, x, y):
    for kind in ("mouseMoved", "mousePressed", "mouseReleased"):
        page.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left", "clickCount": 1})


def test_a_late_group_answer_does_not_move_rows_under_the_pointer(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    monkeypatch.setenv(f"FREEHAND_CONNECTION_{a.upper()}_API_KEY", "fake-env")
    gate = gate_models(monkeypatch, B_BASE)
    try:
        start(page, client, wb.create(client))
        new_page(page)
        page.eval("document.getElementById('model').click()")
        page.wait_for(f"Boolean({SWITCH})")
        search(page, "shared")
        page.wait_for(f"{ROWS}.length === 2")
        time.sleep(0.4)
        target = page.eval(f"(() => {{ const b = [...document.querySelectorAll('.model-list button')]"
                           f".find((b) => b.dataset.connection === {json.dumps(c)} && b.title === 'shared');"
                           " const r = b.getBoundingClientRect();"
                           " return {x: r.left + 20, y: r.top + r.height / 2}; })()")
        page.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": target["x"], "y": target["y"]})
        gate.set()                                     # B answers while the pointer rests on C's row
        page.wait_for(f"performance.getEntriesByType('resource').some(r => r.name.includes('models?connection={b}'))")
        page.eval("new Promise(resolve => requestAnimationFrame(() => resolve(true)))")
        under = page.eval(f"(() => {{ const b = document.elementFromPoint({target['x']}, {target['y']})"
                          ".closest('button'); return b && {title: b.title, connection: b.dataset.connection}; })()")
        assert under == {"title": "shared", "connection": c}     # the row did not move under the pointer
        click_at(page, target["x"], target["y"])
        page.wait_for(f"{CURRENT}?.dataset.connection === {c!r}")
        assert wb.get(client, "connections")[1]["active"] == c
    finally:
        gate.set()
    clean(page)


def test_short_windows_keep_the_panel_off_the_chip(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    monkeypatch.setenv(f"FREEHAND_CONNECTION_{a.upper()}_API_KEY", "fake-env")
    lists = ui.models_now
    many = [f"a-model-{k}" for k in range(40)]
    monkeypatch.setattr(ui, "models_now", lambda cfg: many if cfg["api_base"] == A_BASE else list(lists(cfg)))
    start(page, client, wb.create(client))
    new_page(page)
    geo = ("(() => { const r = (n) => n && n.getBoundingClientRect();"
           " const chip = r(document.getElementById('model')), pop = r(document.querySelector('.pop.models'));"
           " return {pop_bottom: pop.bottom, chip_top: chip.top, vh: innerHeight}; })()")
    for w, h in ((1280, 600), (1280, 500), (1280, 440)):
        page.set_viewport(w, h)
        page.eval("closeMenus()")
        page.eval("document.getElementById('model').click()")
        page.wait_for(f"!view.modelsLoading && Boolean({SWITCH}) && {ROWS}.length === 40")
        time.sleep(0.4)
        out = page.eval(geo)
        assert out["pop_bottom"] <= out["chip_top"] + 1, (w, h, out)   # the panel never covers the chip
        assert out["pop_bottom"] <= out["vh"], (w, h, out)             # and never runs off screen
    clean(page)


def test_namesake_options_are_distinguished_by_their_group(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    search(page, "shared")
    page.wait_for(f"{ROWS}.length === 3")
    page.call("Accessibility.enable", {})
    tree = page.call("Accessibility.getFullAXTree", {})["nodes"]
    names = [n.get("name", {}).get("value", "") for n in tree if n.get("role", {}).get("value") == "option"]
    assert len(names) == len(set(names)) == 3
    assert all("shared" in n.lower() for n in names)
    clean(page)


def test_an_exact_id_another_connection_lists_is_highlighted_there(client, chrome_page, monkeypatch):
    # typing an id that the default connection does not list but a group does: the group's row is the highlight,
    # not "Use “id”" on the default connection (which would save the id as its default model)
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    page.eval("document.querySelector('.pop.models input').focus()")
    page.call("Input.insertText", {"text": DEEPSEEK[0]})
    page.wait_for(f"Boolean({option(b, DEEPSEEK[0])})")
    on = page.eval("(() => { const b = document.querySelector('.pop.models button.on');"
                   " return {title: b.title, connection: b.dataset.connection}; })()")
    assert on["title"] == DEEPSEEK[0] and on["connection"] == b
    assert page.eval(ROWS) == [DEEPSEEK[0]]
    e2e._press(page, "Enter", 13)
    page.wait_for(f"modelNow() === {json.dumps(DEEPSEEK[0])} && !document.querySelector('.pop.models')")
    assert wb.get(client, "connections")[1]["active"] == b
    page.eval("ensureSession()")
    cfg = client.hub.controller(page.eval("view.session")).agent.cfg
    assert cfg["connection_id"] == b and cfg["model"] == DEEPSEEK[0]
    clean(page)


def test_group_rows_are_styled_like_default_rows(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    lists = ui.models_now
    monkeypatch.setattr(ui, "models_now", lambda cfg: ["acme/gemini-pro", *GEMINI]
                        if cfg["api_base"] == C_BASE else list(lists(cfg)))
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    search(page, "-")
    page.wait_for(f"Boolean({option(c, 'acme/gemini-pro')})")
    time.sleep(0.4)
    style = ("((b) => { const s = getComputedStyle(b), src = b.querySelector('.source');"
             " const t = src && getComputedStyle(src); const br = b.getBoundingClientRect();"
             " const sr = src && src.getBoundingClientRect();"
             " return {justify: s.justifyContent, gap: s.columnGap, radius: s.borderTopLeftRadius,"
             " source: t && {size: t.fontSize, color: t.color, ws: t.whiteSpace,"
             " right_gap: Math.round(br.right - sr.right)}}; })")
    default_row = page.eval(f"{style}(document.querySelector('.model-list button[title=\"{CLAUDE}\"]'))")
    group_row = page.eval(f"{style}(document.querySelector('.model-list button[title=\"acme/gemini-pro\"]'))")
    # every field but the pixel-rounded gap is exactly equal; the gap may round ±1px while the panel settles
    assert group_row["justify"] == default_row["justify"]
    assert group_row["gap"] == default_row["gap"] and group_row["radius"] == default_row["radius"]
    assert {k: v for k, v in group_row["source"].items() if k != "right_gap"} == \
        {k: v for k, v in default_row["source"].items() if k != "right_gap"}
    assert abs(group_row["source"]["right_gap"] - default_row["source"]["right_gap"]) <= 1
    clean(page)


def test_a_keyless_openai_chat_connection_lists_models_in_its_group(client, chrome_page, monkeypatch):
    # the "Custom compatible service" preset saves auth "api_key"; without a key the connection still lists and
    # runs, so its group must show its models, not the "add a key" note — while Settings keeps showing it as not
    # ready, exactly as on main
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    e = connections.add(client, "Local vLLM", {"provider": "openai-chat", "api_base": "http://localhost:8000/v1",
                                                "auth": "api_key"})
    lists = ui.models_now

    def models(cfg, *args, **kwargs):
        return list(lists(cfg)) if cfg["api_base"] != "http://localhost:8000/v1" else ["qwen-local", "qwen-big"]

    monkeypatch.setattr(ui, "models_now", models)
    monkeypatch.setattr(ui, "list_models", models)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    browse(page, e)
    page.wait_for(f"{ROWS}.length === 2")
    assert page.eval(ROWS) == ["qwen-local", "qwen-big"]
    # Settings → Models still reports it as not ready (the same status text main shows for a keyless connection)
    page.eval("closeMenus(); void openSettings('account')")
    page.wait_for("Boolean(document.querySelector('#dialog .model-conn'))")
    state = page.eval(f"[...document.querySelectorAll('#dialog .model-conn')]"
                      f".find((r) => r.dataset.connection === {json.dumps(e)}).querySelector('.state').textContent")
    assert state == "Needs an API key"
    clean(page)


def test_typing_after_navigating_moves_the_highlight_to_the_first_match(client, chrome_page, monkeypatch):
    # on main, a changed query highlights its first match; arrowing first must not pin the old row
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    e2e._press(page, "ArrowDown", 40)
    assert page.eval(ON) == {"title": "shared", "connection": a}
    search(page, "s")
    page.wait_for(f"Boolean({option(b, 'shared')})")
    e2e._press(page, "ArrowDown", 40)
    search(page, "sh")
    assert page.eval(ON) == {"title": "shared", "connection": a}
    clean(page)


def test_typing_an_exact_id_of_a_group_wins_over_a_prefix_match_of_the_default_list(
        client, chrome_page, monkeypatch):
    # the default list offers "d-twox", another connection lists "d-two": typing "d-two" must highlight the
    # exact group row, not the default list's prefix match, so Enter switches to that connection
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    monkeypatch.setattr(ui, "models_now", lambda cfg: {A_BASE: [CLAUDE, "shared", "d-twox"],
                                                       B_BASE: [*DEEPSEEK, "d-two"],
                                                       C_BASE: [*GEMINI, "shared"]}[cfg["api_base"]])
    start(page, client, wb.create(client))
    new_page(page)
    page.eval("closeMenus(); pickModelAndEffort()")
    page.wait_for("!view.modelsLoading")
    page.call("Input.insertText", {"text": "d-two"})
    page.wait_for(f"Boolean({option(b, 'd-two')})")
    on = page.eval("(() => { const b = document.querySelector('.pop.models button.on');"
                   " return {title: b.title, connection: b.dataset.connection || null}; })()")
    assert on == {"title": "d-two", "connection": b}
    assert page.eval("document.querySelector('.model-list button').title") == "d-twox"   # kept, not preselected
    e2e._press(page, "Enter", 13)
    page.wait_for("modelNow() === 'd-two' && !document.querySelector('.pop.models')")
    assert wb.get(client, "connections")[1]["active"] == b
    page.eval("ensureSession()")
    cfg = client.hub.controller(page.eval("view.session")).agent.cfg
    assert cfg["connection_id"] == b and cfg["model"] == "d-two"
    clean(page)


def test_typing_an_id_the_default_list_also_lists_stays_on_the_default_connection(
        client, chrome_page, monkeypatch):
    # "shared" is listed by the default connection and by every group: typing it in full must highlight the
    # default list's own row (main's behaviour), so Enter picks the model there and activates nothing
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    open_picker(page)
    page.eval("window.realApi = api; window.connectionCalls = []; "
              "api = (u, b) => (u === '/api/workbench/connection' && connectionCalls.push(b), realApi(u, b))")
    page.eval("document.querySelector('.pop.models input').focus()")
    page.call("Input.insertText", {"text": "shared"})
    page.wait_for(f"{ROWS}.length === 3")
    rows = ".model-list button.on"
    page.wait_for(f"document.querySelectorAll('{rows}').length === 1")
    on = page.eval(f"(() => {{ const b = document.querySelector('{rows}');"
                   " return {title: b.title, connection: b.dataset.connection || null}; })()")
    assert on == {"title": "shared", "connection": a}    # the default list's own row, not a group's
    e2e._press(page, "Enter", 13)
    page.wait_for("modelNow() === 'shared' && !document.querySelector('.pop.models')")
    assert page.eval("connectionCalls") == []               # no activation: the connection did not switch
    assert wb.get(client, "connections")[1]["active"] == a
    page.eval("api = realApi")
    clean(page)


def test_favorites_show_their_connection_and_route_in_the_list_and_composer(client, chrome_page, monkeypatch):
    page = chrome_page
    models = {A_BASE: ["openai/gpt-4.1", "OpenAI/gpt-5.2", "gemini-pro"],
              B_BASE: ["substrate-gpt-4.1", "copilot-gpt-4.1"]}
    for base, name in [(A_BASE, "OpenRouter"), (B_BASE, "Gateway")]:
        connections.add(client, name, {"provider": "openai-chat", "api_base": base, "auth": "none",
                                       "model": models[base][0]}, default=base == A_BASE)
    monkeypatch.setattr(ui, "models_now", lambda cfg: models[cfg["api_base"]])
    sid = wb.create(client)
    start(page, client, sid)
    new_page(page)
    mp.picker(page)
    page.wait_for(f"Boolean({SWITCH})")
    page.eval("document.querySelector('.model-list .star').click()")
    sources = "[...document.querySelectorAll('.pop.models button .source')].map(s => s.textContent)"
    chip = "document.querySelector('#model .source')?.textContent"
    assert page.eval(sources) == []  # the connection is in the switcher; one prefix needs no extra label
    assert page.eval(chip) == "OpenRouter"
    for query, expected in [("gateway", ["Gateway › substrate", "Gateway › copilot"]),
                            ("SUBSTRATE", ["Gateway › substrate"])]:
        page.eval(f"document.querySelector('.models input').value = {json.dumps(query)}; "
                  "document.querySelector('.models input').dispatchEvent(new Event('input'))")
        page.wait_for(f"{sources}.length === {len(expected)}")
        assert page.eval(sources) == expected
        assert page.eval("document.querySelector('.pop.models button.on').title") == "substrate-gpt-4.1"
    e2e._press(page, "Enter", 13)
    page.wait_for("modelNow() === 'substrate-gpt-4.1' && !document.querySelector('.pop.models')")
    page.wait_for("!view.modelsLoading")
    assert page.eval(chip) == "Gateway › substrate"
    mp.picker(page)
    page.wait_for(f"Boolean({SWITCH})")
    assert page.eval(sources) == ["substrate", "copilot"]
    page.eval("closeMenus()")
    page.eval(f"openSession({json.dumps(sid)})")
    assert mp.picker(page) == models[A_BASE]
    page.wait_for(f"Boolean({SWITCH})")  # a conversation names its connection in the switcher too
    assert page.eval(sources) == [] and page.eval(chip) == "OpenRouter"
    clean(page)


def test_browsing_is_local_and_clicking_keeps_the_same_panel(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, _ = services(client, monkeypatch)
    start(page, client, wb.create(client))
    new_page(page)
    assert mp.picker(page) == [CLAUDE, "shared"]
    page.eval("window.panel = document.querySelector('.pop.models'); true")
    assert page.eval("panel.querySelectorAll('[role=listbox]').length") == 1
    page.wait_for("Boolean(panel.querySelector('.picker-switch:not([hidden])'))", timeout=2)
    time.sleep(0.3)  # let the opening animation finish before clicking at measured coordinates
    click_control(page, ".picker-switch")
    click_control(page, f'.picker-item[data-connection="{b}"]')
    page.wait_for("panel.querySelectorAll('.model-list button').length === 3")
    assert connections.state(client)["active"] == a
    assert page.eval("!panel.querySelector('.model-heading') && !panel.querySelector('.model-list .current')")
    click_control(page, ".model-list button:nth-of-type(2)")
    page.wait_for(f"panel.querySelector('.model-list .current')?.title === {json.dumps(DEEPSEEK[1])}")
    assert connections.state(client)["active"] == b
    assert page.eval("panel.isConnected && panel.querySelector('.model-list button').title") == DEEPSEEK[0]
    click_control(page, ".seg button:first-child")
    page.wait_for("panel.querySelector('.seg .on') === panel.querySelector('.seg button')")
    assert page.eval("panel.isConnected && document.activeElement === panel.querySelector('input')")
    e2e._press(page, "Escape", 27)
    assert page.eval("!panel.isConnected")
    assert mp.picker(page) == [*DEEPSEEK, "shared"]
    assert page.eval("!document.querySelector('.model-list .model-heading')")
    click_control(page, "#model")
    assert page.eval("!document.querySelector('.pop.models')")
    click_control(page, "#model")
    page.wait_for(f"Boolean({SWITCH})")
    # The panel overlaps part of the composer. Click the exposed left edge of the text area.
    x, y = page.eval("(() => {const r = $('input').getBoundingClientRect(); return [r.left + 8, r.top + 6]})()")
    assert page.eval(f"document.elementFromPoint({x}, {y}) === $('input')")
    click_at(page, x, y)
    assert page.eval("!document.querySelector('.pop.models') && document.activeElement === $('input')")
    clean(page)


def test_a_conversation_moves_to_another_connections_model(client, chrome_page, monkeypatch):
    page = chrome_page
    a, b, c = services(client, monkeypatch)
    sid = wb.create(client)
    start(page, client, sid)
    open_picker(page)
    page.eval(f"{SWITCH}.click()")
    assert page.eval(ITEMS) == ["A", "OpenAI", "B", "C"]
    assert page.eval("document.querySelector('.picker-item[aria-checked=true]').textContent") == "ACurrent"
    page.eval(f"{SWITCH}.click()")
    browse(page, b)
    page.wait_for(f"Boolean({option(b, DEEPSEEK[1])})")
    page.eval(f"{option(b, DEEPSEEK[1])}.click()")
    page.wait_for(f"pickerConnection() === {b!r} && modelNow() === {DEEPSEEK[1]!r} "
                  "&& !document.querySelector('.pop.models')")
    toasts = page.eval("[...document.querySelectorAll('.toast')].map((t) => t.textContent)")
    assert f"This conversation now uses {DEEPSEEK[1]} on B" in toasts
    cfg = client.hub.controller(sid).agent.cfg
    assert cfg["connection_id"] == b and cfg["api_base"] == B_BASE and cfg["provider"] == "openai-chat"
    assert wb.get(client, "connections")[1]["active"] == a      # new conversations keep their default
    page.wait_for("!view.modelsLoading")
    assert page.eval(CHIP) == DEEPSEEK[1]
    assert mp.picker(page) == [*DEEPSEEK, "shared"]              # the conversation's own list is B's now
    page.wait_for(f"Boolean({SWITCH})")
    assert page.eval(f"{CURRENT}.title") == DEEPSEEK[1]
    clean(page)
