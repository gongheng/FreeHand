"""Details a person notices on first use: one click to see the work, what a turn changed beside its answer, a theme
where the appearance is, and a message that waits for a model instead of being asked about a folder first."""
from __future__ import annotations

import json

import browser_ui as ui
import test_web_timeline as timeline
from freehand import session

page = timeline.page


def turn(commands, changed=True):
    at = 1732500000
    events = [{"type": "user", "n": 0, "at": at, "text": "fix the rates"}]
    for i, command in enumerate(commands):
        events.append({"type": "tool", "at": at + 1 + i, "name": "bash", "args": {"command": command}, "ok": True,
                       "output": "fine", "status": "0.1s"})
    events.append({"type": "assistant", "at": at + 20, "text": "Fixed: **convert** divides now."})
    if changed:
        events.append({"type": "changes", "at": at + 21, "files": [{"path": "src/rates.py", "added": 3,
                                                                     "deleted": 1}], "commit": "abc", "to": "def"})
    events.append({"type": "turn_end", "at": at + 22, "status": "done"})
    return events


def test_one_click_on_a_turns_line_shows_its_commands(page):
    page.eval(f"drawHistory({json.dumps(turn(['ls', 'cat src/rates.py', 'pytest -q']))})")
    page.wait_for("Boolean(document.querySelector('#log .turn > summary'))")
    ui.click(page, "#log .turn > summary")
    page.wait_for("document.querySelector('#log .turn').open")
    # the run inside stands open, and its own line (which says what the turn's line says) is not drawn
    assert page.eval("document.querySelector('#log .turn .work.cmds').open")
    assert page.eval("getComputedStyle(document.querySelector('#log .turn .work.cmds > summary')).display") == "none"
    commands = "[...document.querySelectorAll('#log .turn .step .cmd')].filter(n => n.checkVisibility()).length"
    assert page.eval(commands) == 3
    assert "commands" not in page.eval("document.querySelector('#log .turn > summary').textContent")


def test_what_a_turn_changed_sits_with_its_answer_above_its_copy_and_time(page):
    page.eval(f"drawHistory({json.dumps(turn(['ls']))})")
    page.wait_for("Boolean(document.querySelector('#log .say.final .foot'))")
    answer = "document.querySelector('#log .say.final')"
    assert page.eval(f"{answer}.querySelector(':scope > .note.changed .chip.files') !== null")
    assert page.eval(f"{answer}.querySelector(':scope > .note.changed').nextElementSibling.matches('.foot')")
    assert page.eval("document.querySelectorAll('#log > .note .chip.files').length") == 0
    # a turn that changed nothing has no card, and its answer is as it was
    page.eval(f"drawHistory({json.dumps(turn(['ls'], changed=False))})")
    page.wait_for("Boolean(document.querySelector('#log .say.final .foot'))")
    assert page.eval("document.querySelector('#log .note.changed')") is None


def test_what_the_person_sent_is_a_bubble_on_the_right_as_wide_as_its_words(page):
    at = 1732500000
    events = [{"type": "user", "n": 0, "at": at, "text": "那就这样回复他吧"},
              {"type": "assistant", "at": at + 1, "text": "Replied."}, {"type": "turn_end", "at": at + 2},
              {"type": "user", "n": 1, "at": at + 3, "text": "the rates are still wrong after the last change " * 12},
              {"type": "assistant", "at": at + 4, "text": "Looking."}, {"type": "turn_end", "at": at + 5}]
    for width in (1440, 390):
        page.set_viewport(width, 900)
        page.eval(f"drawHistory({json.dumps(events)})")
        page.wait_for("document.querySelectorAll('#log > .you > .text').length === 2")
        assert page.eval("""(() => {
          const box = n => n.getBoundingClientRect();
          const [short, long] = [...document.querySelectorAll('#log > .you')].map(n => [box(n), box(n.firstChild)]);
          const say = box(document.querySelector('#log > .say')), field = box(document.querySelector('#composer'));
          const style = getComputedStyle(document.querySelector('#log > .you > .text'));
          return short[1].width < short[0].width / 2 && short[1].height < 48        // a few words stay a few words
            && Math.abs(short[1].right - short[0].right) < 1 && Math.abs(long[1].right - long[0].right) < 1
            && Math.abs(short[0].left - say.left) < 1 && Math.abs(short[0].right - say.right) < 1
            && long[1].left - long[0].left >= 16 && long[1].height > 60            // a long one wraps short of the row
            && short[1].width < field.width / 2                                    // and is not a second composer
            && style.borderTopColor === 'rgba(0, 0, 0, 0)' && document.documentElement.scrollWidth <= innerWidth;
        })()""")
    page.set_viewport(1440, 900)
    ui.click(page, "#log > .you > .text")                 # the pointer over the words shows what can be done with them
    assert page.eval("getComputedStyle(document.querySelector('#log > .you .acts')).opacity") == "1"
    assert page.eval("""(() => {
      const row = document.querySelector('#log > .you'), acts = row.querySelector('.acts').getBoundingClientRect();
      return acts.top >= row.querySelector('.text').getBoundingClientRect().bottom
        && acts.right <= row.getBoundingClientRect().right;
    })()""")


def conversation(page, answers=1):
    at = 1732500000
    events = [{"type": "user", "n": 0, "at": at, "text": "What changed in the importer?"},
              {"type": "assistant", "at": at + 1, "text": "\n\n".join(["It reads the file row by row."] * answers)},
              {"type": "turn_end", "at": at + 2}]
    page.eval(f"drawHistory({json.dumps(events)})")
    page.wait_for("Boolean(document.querySelector('#log > .say'))")


def test_a_notice_is_as_wide_as_its_words_and_not_one_more_outlined_box_over_the_input(page):
    conversation(page)
    page.set_viewport(1440, 900)
    page.eval("notice('The folder /Users/demo/reports does not exist.')")
    assert page.eval("""(() => {
      const box = n => n.getBoundingClientRect();
      const note = $('notice'), n = box(note), field = box($('composer')), style = getComputedStyle(note);
      const words = box(note.firstChild), mark = box(note.querySelector('.mark')), close = note.querySelector('.close');
      return n.width < field.width / 2 && n.height < 40                            // one line, short of the input
        && Math.abs((n.left + n.right) / 2 - (field.left + field.right) / 2) < 1   // over its middle
        && style.borderTopWidth === '0px'
        && style.backgroundColor !== getComputedStyle($('composer')).backgroundColor
        && mark.right <= words.left && words.right <= box(close).left              // mark, words, then the ✕
        && Boolean(close.querySelector('svg')) && !close.textContent               // drawn, as every other ✕ is
        && note.textContent === 'The folder /Users/demo/reports does not exist.';
    })()""")
    page.set_viewport(390, 844)                           # on a phone the same words wrap inside the input's width
    assert page.eval("""(() => {
      const n = $('notice').getBoundingClientRect(), field = $('composer').getBoundingClientRect();
      return n.left >= field.left && n.right <= field.right && document.documentElement.scrollWidth <= innerWidth;
    })()""")
    page.set_viewport(1440, 900)
    page.eval("view.diag.push({at: '', where: 'ui', detail: 'x'});"
              " notice('It did not answer in time. '.repeat(12), {copyDiag: true})")
    assert page.eval("""(() => {
      const box = n => n.getBoundingClientRect(), note = $('notice'), n = box(note), field = box($('composer'));
      const words = box(note.firstChild), button = box(note.querySelector('.btn'));
      return n.left >= field.left && n.right <= field.right && n.height > 40        // many words wrap inside it
        && words.right <= button.left && button.right <= box(note.querySelector('.close')).left
        && n.bottom <= field.top;
    })()""")
    ui.click(page, "#notice .close")
    assert page.eval("$('notice').hidden && document.activeElement === input")


def test_a_passing_notice_stands_clear_of_the_composer_and_over_the_conversation(page, tmp_path):
    page.set_viewport(1440, 900)
    clear = """(() => {
      const box = n => n.getBoundingClientRect(), t = box($('toasts')), dock = box($('dock'));
      const field = box($('composer')), latest = $('latest').hidden ? null : box($('latest'));
      return [t.bottom <= field.top || t.top >= dock.bottom,                         // not on the input or its keys
              Math.abs((t.left + t.right) / 2 - (field.left + field.right) / 2) <= 1, // over the conversation's middle
              !latest || t.bottom <= latest.top, t.top > 0];
    })()"""
    page.eval("toast('Image copied')")                    # the welcome page: the input is mid-window, the foot is free
    assert page.eval(clear) == [True, True, True, True]
    assert page.eval("innerHeight - $('toasts').getBoundingClientRect().bottom") <= 30
    page.eval("$('toasts').replaceChildren()")
    session.set_trust(tmp_path, True)                     # "Back to latest" belongs to an open session
    page.eval("api('/api/sessions', {}).then((made) => openSession(made.id)).then(() => true)")
    page.wait_for("Boolean(view.session && view.state)")
    conversation(page, answers=60)
    page.eval("toast('“Tidy the importer” is done', ['Open', () => {}], 'done')")
    assert page.eval(clear) == [True, True, True, True]
    assert page.eval("$('dock').getBoundingClientRect().top - $('toasts').getBoundingClientRect().bottom") <= 16
    page.eval("setInput('one\\ntwo\\nthree\\nfour\\nfive\\nsix'); grow()")     # the input grows under it
    page.wait_for(f"{clear}[0]")
    page.eval("log.scrollTop = 0")                        # "Back to latest" comes while the notice is up
    page.wait_for(f"!$('latest').hidden && {clear}[2]")
    assert page.eval(clear) == [True, True, True, True]
    page.eval("void openSettings('defaults')")
    page.wait_for("dialog.open && $('toasts').parentElement === dialog")
    assert page.eval("""(() => {                          // over a dialog there is no input to keep clear of
      const t = $('toasts').getBoundingClientRect();
      return Math.abs((t.left + t.right) / 2 - innerWidth / 2) <= 1 && innerHeight - t.bottom <= 30;
    })()""")
    page.eval("$('toasts').replaceChildren(); dialog.close()")


def test_a_failed_turn_is_read_in_plain_text_beside_a_red_mark_and_retried_with_a_button(page):
    page.eval("drawHistory([]); show({type:'user', n:0, text:'Check this'}); show({type:'turn_end', status:'error',"
              " summary:'The model service refused the request. See https://status.example.com/now for more.'})")
    page.wait_for("Boolean(log.querySelector('.receipt.err .again'))")
    look = page.eval("""(() => {
      const box = log.querySelector('.receipt.err'), css = (n) => getComputedStyle(n);
      const said = box.querySelector('.said'), again = box.querySelector('.again'), mark = box.querySelector('.mark');
      const red = css(mark).color;
      return {order: [...box.children].map(n => n.className), svg: Boolean(mark.querySelector('svg.i')),
              plain: css(said).color !== red, link: said.querySelector('a')?.href, tag: again.tagName,
              edge: css(again).borderTopWidth, line: css(again).textDecorationLine,
              beside: again.getBoundingClientRect().left >= said.getBoundingClientRect().right};
    })()""")
    assert look == {"order": ["mark", "said", "again"], "svg": True, "plain": True, "tag": "BUTTON", "edge": "1px",
                    "link": "https://status.example.com/now", "line": "none", "beside": True}, look
    # a turn the person stopped was never an error: it stays a quiet line without a mark
    page.eval("drawHistory([]); show({type:'user', n:0, text:'Check this'}); show({type:'turn_end',"
              " status:'interrupted', summary:'Stopped by you.'})")
    assert page.eval("[...log.querySelectorAll('.receipt')].map(r => [r.className.trim(), r.children.length])") \
        == [["receipt", 0]]


def test_the_send_button_steps_back_while_there_is_nothing_to_send(page):
    assert page.eval("$('send').classList.contains('empty')")
    page.eval("$('input').focus()")
    page.call("Input.insertText", {"text": "hello"})
    page.wait_for("!$('send').classList.contains('empty')")
    assert float(page.eval("getComputedStyle($('send')).opacity")) == 1
    page.eval("setInput(''); $('input').dispatchEvent(new Event('input'))")
    page.wait_for("$('send').classList.contains('empty')")


def test_a_message_without_a_model_opens_the_way_to_connect_one_and_stays(page):
    # the isolated home has no sign-in and no key: nothing to send the message with
    assert page.eval("view.overview.ready") is False
    page.eval("$('input').focus()")
    page.call("Input.insertText", {"text": "explain this project"})
    ui.key(page, "Enter")
    page.wait_for("dialog.open && dialog.classList.contains('settings')")
    # straight to the accounts, with no question about the folder first and no session made
    assert page.eval("document.querySelector('#dialog nav button.on').textContent") == "Models"
    assert page.eval("document.querySelectorAll('dialog[open]').length") == 1
    assert page.eval("view.session") is None
    assert page.eval("$('input').value") == "explain this project"
    assert page.eval("!$('notice').hidden && $('notice').textContent.includes('Connect a model')")
    # once a model is connected, the note has said what it had to
    page.eval("dialog.close(); view.overview.ready = true; log.replaceChildren(welcome())")
    assert page.eval("$('notice').hidden")


def test_the_theme_is_chosen_with_the_rest_of_the_appearance(page):
    ui.click(page, "#settings")
    page.wait_for("dialog.open")
    page.eval("document.querySelector('#dialog nav button[data-tab=\"appearance\"]').click()")
    rows = "[...document.querySelectorAll('#dialog .card')]"
    page.wait_for(f"{rows}.some(r => r.textContent.startsWith('Theme'))")
    # the theme is three glyphs, as the system draws it; each keeps its name for a screen reader and a tooltip
    assert page.eval("[...document.querySelectorAll('#dialog .card .seg button.glyph')]"
                     ".map(b => [b.title, b.textContent, Boolean(b.querySelector('svg'))])") \
        == [["System", "System", True], ["Light", "Light", True], ["Dark", "Dark", True]]
    # and sits in the middle of its pill, not on a line of text
    offsets = page.eval("[...document.querySelectorAll('#dialog .card .seg button.glyph')].map(b => {"
                        "const o = b.getBoundingClientRect(), i = b.querySelector('svg').getBoundingClientRect();"
                        "return Math.abs((o.top + o.bottom) - (i.top + i.bottom)) / 2})")
    assert max(offsets) < 1
    page.eval("[...document.querySelectorAll('#dialog .card .seg button')]"
              ".find(b => b.textContent === 'Dark').click()")
    page.wait_for("document.documentElement.dataset.theme === 'dark'")
    page.wait_for("[...document.querySelectorAll('#dialog .card .seg button.on')]"
                  ".some(b => b.textContent === 'Dark')")
    assert page.eval("api('/api/state').then(s => s.theme)") == "dark"
    # Defaults has what it is named for, under headings that say so
    page.eval("document.querySelector('#dialog nav button[data-tab=\"defaults\"]').click()")
    page.wait_for("document.querySelector('#dialog .pane').textContent.includes('Notifications')")
    pane = page.eval("document.querySelector('#dialog .pane').textContent")
    assert "Theme" not in pane and "Conversation" in pane
    # the font size is picked from sizes, not typed
    page.eval("document.querySelector('#dialog nav button[data-tab=\"appearance\"]').click()")
    page.wait_for(f"{rows}.some(r => r.textContent.startsWith('Font size'))")
    sizes = page.eval(f"{rows}.find(r => r.textContent.startsWith('Font size')).querySelector('select').options.length")
    assert sizes >= 9


def test_the_switchers_enter_mark_is_on_the_row_enter_would_open(page):
    page.eval("commandPalette()")
    page.wait_for("document.querySelectorAll('.palette-option').length > 2")
    shown = ("[...document.querySelectorAll('.palette-option kbd.enter')]"
             ".filter(k => getComputedStyle(k).visibility === 'visible').length")
    assert page.eval(shown) == 1
    assert page.eval("document.querySelector('.palette-option.on kbd.enter') !== null")


def right_click(page, selector):
    x, y = page.eval("(() => { const r = document.querySelector(" + json.dumps(selector)
                     + ").getBoundingClientRect(); return [r.left + r.width / 3, r.top + r.height / 2]; })()")
    page.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
    for kind in ("mousePressed", "mouseReleased"):
        page.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "right", "clickCount": 1})


def test_a_right_click_on_a_session_or_a_project_opens_its_menu(page):
    page.eval("Object.assign(view.overview.projects[0], {count: 1, sessions: [{id: 'listed', title: 'Fix the rates', "
              "updated: Date.now() / 1000, cwd: view.overview.projects[0].path}]}); drawSessions()")
    page.wait_for("Boolean(document.querySelector('#project-list .row'))")
    right_click(page, "#project-list .row")
    page.wait_for("Boolean(document.querySelector('.pop'))")
    items = page.eval("[...document.querySelectorAll('.pop button')].map(b => b.textContent)")
    assert "Rename" in items and "Delete" in items
    assert page.eval("view.session") is None                     # its menu, not the session opened
    page.eval("closeMenus()")
    right_click(page, "#project-list .proj-head")
    page.wait_for("Boolean(document.querySelector('.pop'))")
    assert "Copy its path" in page.eval("[...document.querySelectorAll('.pop button')].map(b => b.textContent)")
    assert page.eval("document.querySelector('#project-list .row') !== null")   # not folded by the same click


def test_settings_reads_as_a_preferences_window_of_grouped_rows(page):
    page.eval("view.overview.ready = true")             # with a model to talk to, Settings opens on General
    ui.click(page, "#settings")
    page.wait_for("Boolean(document.querySelector('#dialog .pane .card'))")
    assert page.eval("document.querySelector('#dialog nav button.on').textContent") == "General"
    assert page.eval("document.querySelector('#dialog .page-head h2').textContent") == "General"
    assert page.eval("document.querySelector('#dialog .page-head p').textContent").startswith("How conversations")
    # no bar across the top: the close button floats in the corner, the nav says what the window is
    assert page.eval("document.querySelector('.settings-header')") is None
    assert page.eval("document.querySelector('#dialog .settings-close').getAttribute('aria-label')") == \
        "Close settings"
    assert page.eval("document.querySelector('#dialog nav .settings-caption').textContent") == "Settings"
    # a run of rows is one card: rounded at its two ends, square where two rows meet
    radii = page.eval("[...document.querySelectorAll('#dialog .pane > .card')].map(c => { "
                      "const s = getComputedStyle(c); return [s.borderTopLeftRadius, s.borderBottomLeftRadius]; })")
    assert radii == [["16px", "0px"], ["0px", "0px"], ["0px", "16px"], ["16px", "16px"]]
    # on or off is a switch, as the system draws one
    assert page.eval("document.querySelector('#dialog .pane .switch').getAttribute('role')") == "switch"
    # the keys have their own page; a shortcut reads as the system writes it
    page.eval("document.querySelector('#dialog .page-head').parentElement.scrollTop = 200")
    page.eval("document.querySelector('#dialog nav button[data-tab=\"shortcuts\"]').click()")
    page.wait_for("Boolean(document.querySelector('#dialog .keys-button'))")
    assert page.eval("document.querySelector('#dialog .settings-page').scrollTop") == 0
    assert page.eval("document.querySelector('#dialog .keys-button').textContent") in ("⌘N", "Ctrl+N")
    assert page.eval("document.querySelector('#dialog .keys-button').dataset.combo") == "Mod+N"
    # About has the version, and the sidebar no longer does
    page.eval("document.querySelector('#dialog nav button[data-tab=\"about\"]').click()")
    page.wait_for("document.querySelector('#dialog .about-hero')?.textContent.startsWith('Freehand ')")
    assert page.eval("$('about').textContent") == ""
    page.eval("document.querySelector('#dialog .settings-close').click()")
    assert not page.eval("dialog.open")


def test_the_side_panel_has_its_tabs_in_its_header_and_never_opens_on_an_empty_preview(page):
    page.eval("keep('freehand.panelTab', 'preview'); window.freehandPanels.togglePanel()")
    page.wait_for("!$('drawer').hidden && Boolean(document.querySelector('#drawer .workbench'))")
    # a preview nobody opened is not what the panel opens on: the files are
    assert page.eval("freehandWorkbench.selected()") == "files"
    assert page.eval("document.querySelector('.drawer-tabs').parentElement.matches('#drawer > header')")
    assert page.eval("$('drawer').classList.contains('tabbed')")
    assert page.eval("getComputedStyle($('drawer-title')).visibility") == "hidden"
    assert page.eval("document.querySelector('.drawer-tabs button.on').textContent") == "Files"
    assert page.eval("document.querySelector('#drawer-tools .refresh').getAttribute('aria-label')") == "Refresh"
    assert page.eval("document.querySelector('#drawer-tools .refresh .i') !== null")
    # before there is a conversation, the panel says what it will show, in the middle of its space
    page.wait_for("Boolean(document.querySelector('#drawer .workbench .panel-empty'))")
    assert page.eval("document.querySelector('#drawer .panel-empty h3').textContent") == "No conversation yet"


def test_the_project_menu_offers_every_project_and_ticks_the_one_in_use(page):
    page.eval("view.overview.ready = true; view.overview.projects = Array.from({length: 15}, (_, i) => "
              "({path: '/work/p' + i, name: 'p' + i, sessions: [], count: 0})); view.cwd = '/work/p3'; "
              "log.replaceChildren(welcome())")
    ui.click(page, "#log .welcome .where")
    page.wait_for("Boolean(document.querySelector('.pop.projects-menu'))")
    names = page.eval("[...document.querySelectorAll('.pop.projects-menu .project-list .menu-label')]"
                      ".map(n => n.textContent)")
    assert [n for n in names if n.startswith("p")] == [f"p{i}" for i in range(15)]
    assert names[0] == "Conversation" and "No project" not in names
    assert page.eval("document.querySelector('.pop.projects-menu .project-add').textContent") == "Add a project…"
    ticked = page.eval("[...document.querySelectorAll('.pop.projects-menu .project-list button.current')]"
                       ".map(b => b.querySelector('.menu-label').textContent)")
    assert ticked == ["p3"]
    # A long list scrolls inside the panel; the search and "Add a project…" stay in sight within the window.
    assert page.eval("(() => { const list = document.querySelector('.project-list'); "
                     "return list.scrollHeight > list.clientHeight })()")
    assert page.eval("(() => { const r = document.querySelector('.pop.projects-menu').getBoundingClientRect(); "
                     "return r.top >= 0 && r.bottom <= innerHeight })()")
    assert page.eval("document.activeElement.matches('.pop.projects-menu input[type=search]')")
    ui.review_screenshots(page, "project-picker")
    page.eval("const s = document.querySelector('.pop.projects-menu input'); s.value = 'p1'; "
              "s.dispatchEvent(new Event('input'))")
    names = page.eval("[...document.querySelectorAll('.pop.projects-menu .project-list .menu-label')]"
                      ".map(n => n.textContent)")
    assert names == ["p1"] + [f"p{i}" for i in range(10, 15)]


def test_the_model_picker_says_names_as_people_do_and_which_service_offers_each(page):
    page.wait_for("!view.modelsLoading")
    page.eval("view.overview.ready = true; view.overview.model = 'acme-gpt-6.1-sol'; "
              "view.models = ['acme-gpt-6.1-sol', 'relay-gpt-6.1-sol', 'claude-opus-5-5']; "
              "prefetchModels = async () => {}; pickModelAndEffort()")
    page.wait_for("Boolean(document.querySelector('.pop.models .model-list button'))")
    rows = page.eval("[...document.querySelectorAll('.pop.models .model-list button')].map(b => "
                     "[b.querySelector('.name').textContent, b.querySelector('.source')?.textContent || '', b.title])")
    # one connection: its name on every row would tell nothing apart, the service behind the gateway does
    assert ["GPT-6.1 Sol", "acme", "acme-gpt-6.1-sol"] in rows
    assert ["GPT-6.1 Sol", "relay", "relay-gpt-6.1-sol"] in rows
    assert ["Claude Opus 5.5", "", "claude-opus-5-5"] in rows
    # the tick sits by the current model's name, in green, so every service's word stays in one column
    assert page.eval("document.querySelector('.pop.models button.current .name').nextElementSibling"
                     ".classList.contains('i')")
    assert page.eval("getComputedStyle(document.querySelector('.pop.models button.current > .i')).color") == \
        page.eval("(() => { const s = document.createElement('span'); s.style.color = 'var(--ok)'; "
                  "document.body.append(s); const c = getComputedStyle(s).color; s.remove(); return c; })()")
    rights = page.eval("[...document.querySelectorAll('.pop.models .source')]"
                       ".map(s => s.getBoundingClientRect().right)")
    assert len(rights) == 2 and max(rights) - min(rights) < 1
    # a search finds a model by the name it shows as well as by its own
    page.call("Input.insertText", {"text": "opus 5.5"})
    page.wait_for("document.querySelectorAll('.pop.models .model-list button').length === 1")
    assert page.eval("document.querySelector('.pop.models .model-list button').title") == "claude-opus-5-5"


def test_while_the_model_works_its_line_stays_at_the_foot_and_what_it_says_comes_in_above_it(page):
    def show(event):
        page.eval(f"show({json.dumps(event)})")

    def say(words):                                   # drawn on the next frame, as it streams
        show({"type": "text", "delta": words})
        page.wait_for(f"[...log.querySelectorAll('.say')].some(n => n.textContent.includes({json.dumps(words)}))")
    order = ("[...log.children].map(n => n.matches('.turn') ? 'line' : n.matches('.you') ? 'you' "
             ": n.matches('.say') ? 'say:' + n.textContent.trim().split(' ')[0] : n.className)")
    page.eval("drawHistory([]); view.state = {busy: true}; show({type: 'user', n: 0, text: 'Look around'}); "
              "show({type: 'model_call', turn: 1})")
    say("First I list the files.")
    assert page.eval(order) == ["you", "say:First", "line"]
    # it comes in softly, once
    assert page.eval("log.querySelector('.say').classList.contains('fresh')")
    show({"type": "tool_start", "name": "bash", "args": {"command": "ls"}})
    assert page.eval(order) == ["you", "say:First", "line"]            # nothing moves when a command starts
    show({"type": "tool_end", "name": "bash", "ok": True, "output": "a b", "status": "0.1s"})
    show({"type": "model_call", "turn": 2})
    say("Then I read the code.")
    assert page.eval(order) == ["you", "say:First", "say:Then", "line"]
    show({"type": "tool_start", "name": "bash", "args": {"command": "cat a"}})
    assert page.eval(order) == ["you", "say:First", "say:Then", "line"]
    assert page.eval("log.querySelectorAll('.turn.live [data-kind=tool]').length") == 2
    # a message sent meanwhile goes in above the line too
    page.eval("add(el('div', 'note queued', 'Queued for the model'))")
    assert page.eval("log.lastElementChild.matches('.turn.live')")
    page.eval("log.querySelector('.note.queued').remove()")
    # over: the line heads the turn and says how long it worked, what was said on the way folds into it, and the
    # answer stays under it
    show({"type": "tool_end", "name": "bash", "ok": True, "output": "code", "status": "0.1s"})
    show({"type": "model_call", "turn": 3})
    say("All good.")
    assert page.eval(order) == ["you", "say:First", "say:Then", "say:All", "line"]
    page.eval("view.state = {busy: false}; show({type: 'turn_end', status: 'done'})")
    assert page.eval(order) == ["you", "line", "say:All"]
    assert page.eval("log.querySelector('.turn > summary').textContent").startswith("Worked")


def test_work_folds_on_its_own_side_of_a_message_sent_meanwhile_however_the_session_is_opened(page):
    at = 1732500000

    def tool(second, command):
        return {"type": "tool", "at": at + second, "name": "bash", "args": {"command": command}, "ok": True,
                "output": "fine", "status": "0.1s"}

    def sent(second, words, **more):
        return {"type": "user", "at": at + second, "text": words, **more}

    def say(second, words):
        return {"type": "assistant", "at": at + second, "text": words}
    working = [sent(0, "Look around", n=0), say(1, "First the files."), tool(2, "ls"), tool(3, "cat a"),
               sent(10, "Only the tests", queued=True), tool(11, "ls tests"),
               sent(20, "And be brief", queued=True), say(21, "Now the tests."), tool(22, "pytest -q")]
    ending = [say(30, "All good."), {"type": "turn_end", "at": at + 31, "status": "done"}]
    # the row of the conversation, with the commands inside each line; a command outside a line shows as "loose"
    order = ("[...log.children].map(n => n.matches('.turn') ? 'line:' + n.querySelectorAll('[data-kind=tool]').length"
             " : n.matches('.you') ? 'you' : n.matches('.say') ? 'say' : n.matches('.work') ? 'loose' : n.className)")

    def show(events):
        for event in events:
            for kind in (("tool_start", "tool_end") if event["type"] == "tool" else (event["type"],)):
                page.eval(f"show({json.dumps({**event, 'type': kind})})")
    live = ["you", "line:2", "you", "line:1", "you", "say", "line:1"]
    over = ["you", "line:2", "you", "line:1", "you", "line:1", "say"]
    # watched from the start
    page.eval("drawHistory([]); view.state = {busy: true}")
    show(working[:5])
    assert page.eval(order) == ["you", "line:2", "you", "line:0"]
    # opened, the line has what was said and the commands in the order they came
    inside = "[...log.querySelector('.turn > .body').children].map(n => n.matches('.say') ? 'say' : 'work')"
    assert page.eval(inside) == ["say", "work"]
    show(working[5:])
    assert page.eval(order) == live
    assert page.eval("[...log.querySelectorAll('.turn')].map(n => n.matches('.live'))") == [False, False, True]
    show(ending)
    assert page.eval(order) == over
    assert not page.eval("Boolean(log.querySelector('.turn.live, .turn.part'))")
    # opened while the model works, after both messages
    page.eval(f"view.state = {{busy: true}}; drawHistory({json.dumps(working)}, true)")
    assert page.eval(order) == live
    show(ending)
    assert page.eval(order) == over
    # opened once it is over
    page.eval(f"view.state = {{busy: false}}; drawHistory({json.dumps(working + ending)})")
    assert page.eval(order) == over
    # a reply that was complete before the message came in is an answer: it stays in sight
    page.eval("drawHistory([]); view.state = {busy: true}")
    show([*working[:4], say(5, "Two files."), working[4]])
    assert page.eval(order) == ["you", "line:2", "say", "you", "line:0"]


def test_the_button_that_deletes_can_be_read_on_either_theme(page):
    contrast = """(() => {
      const lum = c => {
        const v = c.match(/[\\d.]+/g).slice(0, 3).map(x => x / 255)
          .map(x => x <= .03928 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4);
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2];
      };
      const style = getComputedStyle(document.querySelector('#dialog .btn.danger'));
      const [a, b] = [lum(style.color), lum(style.backgroundColor)].sort((x, y) => y - x);
      return (a + .05) / (b + .05);
    })()"""
    page.eval("void confirmDialog('Delete this conversation?', 'It moves to the trash.', 'Delete', {danger: true})")
    page.wait_for("Boolean(document.querySelector('#dialog .btn.danger'))")
    try:
        for theme in ("dark", "light"):
            page.eval(f"applyTheme('{theme}')")
            page.wait_for(f"document.documentElement.dataset.theme === '{theme}'")
            assert page.eval(contrast) >= 4.5, theme
    finally:
        page.eval("dialog.close(); applyTheme('system')")


def test_the_window_edges_are_not_drag_regions_under_an_open_dialog_or_menu(page):
    # macOS works the drag regions out from the page under a dialog, and they win over it: Settings' close button,
    # over the header in a window 800 points tall, moved the window instead of closing Settings
    page.eval("document.documentElement.classList.add('desktop', 'mac')")
    region = "getComputedStyle($('head')).webkitAppRegion"
    assert page.eval(region) == "drag"
    page.eval("void openSettings('defaults')")
    page.wait_for("dialog.open")
    assert page.eval(region) == "no-drag"
    assert page.eval("getComputedStyle(document.querySelector('.drag')).webkitAppRegion") == "no-drag"
    page.eval("document.querySelector('.settings-close').click()")
    page.wait_for("!dialog.open")
    assert page.eval(region) == "drag"
    page.eval("popMenu($('more'), [['Rename', () => {}]])")
    assert page.eval(region) == "no-drag"
    page.eval("closeMenus()")
    assert page.eval(region) == "drag"


def test_a_working_conversation_is_seen_in_a_folded_project_and_its_dot_never_covers_a_title(page):
    now = 1764400000
    page.eval(f"""(() => {{
      const row = (id, title, busy) => ({{id, title, busy, updated: {now}, asked: {now}}});
      view.overview.no_project = {{...view.overview.no_project, sessions: [row('loose', 'Explain the paper', true)],
                                  count: 1}};
      view.overview.projects = [{{path: '/work/app', name: 'app', sessions: [row('a1', 'Fix the build', true),
                                  row('a2', 'Old one', false)], count: 2}},
                                 {{path: '/work/site', name: 'site', sessions: [row('s1', 'Idle', false)], count: 1}}];
      view.folded = new Set(['/work/app', '/work/site']);
      drawSessions();
    }})()""")
    # the conversation's dot is in the row's margin, left of its title
    assert page.eval("(() => { const row = document.querySelector('#conversation-list .row'); "
                     "return row.querySelector('.dot').getBoundingClientRect().right "
                     "<= row.querySelector('.name').getBoundingClientRect().left; })()")
    # folded, the project with a working conversation says so beside its name; the idle one says nothing
    heads = page.eval("[...document.querySelectorAll('#project-list .proj-head')].map(h => "
                      "[h.querySelector('.name').textContent, h.querySelector('.dot')?.className || ''])")
    assert heads == [["app", "dot working"], ["site", ""]]
    assert page.eval("document.querySelector('#project-list .proj-head .dot').title") == "1 conversation working"
    # open, its rows say it, and the head does not say it twice
    page.eval("view.folded.delete('/work/app'); drawSessions()")
    assert page.eval("document.querySelector('#project-list .proj-head .dot')") is None
    assert page.eval("document.querySelectorAll('#project-list .row .dot.working').length") == 1
    # the dot alone says it: the row does not also write "working"
    assert "working" not in page.eval("[...document.querySelectorAll('#sessions .row .meta')]"
                                      ".map(m => m.textContent).join(' ')")


def test_folded_conversations_show_working_then_unread_until_reviewed(page):
    page.eval("""view.overview.no_project.sessions = [
      {id: 'writing', title: 'Release notes', busy: true, updated: 100},
      {id: 'done', title: 'Draft ready', busy: false, updated: 100}
    ];
    seen.done = 0;
    drawSessions();""")
    dot = "document.querySelector('#conversations .side-head .dot')"
    assert page.eval(dot) is None
    ui.click(page, "#conversations-heading")
    assert page.eval(f"{dot}?.className") == "dot working"
    assert page.eval(f"{dot}.getBoundingClientRect().width") > 0
    assert page.eval(f"{dot}.getAttribute('aria-label')") == "1 conversation working"
    page.eval("Object.assign(view.overview.no_project.sessions[0], {busy: false, updated: 110}); drawSessions()")
    assert page.eval(f"{dot}.className") == "dot unread"
    assert page.eval(f"{dot}.title") == "2 conversations finished since you last looked"
    page.eval("freehandLanguage('zh')")
    assert page.eval(f"{dot}.title") == "2 个会话已完成，尚未查看"
    ui.click(page, "#conversations-heading")
    assert page.eval(dot) is None
    assert page.eval("document.querySelectorAll('#conversation-list .row.unread').length") == 2
    ui.click(page, "#conversations-heading")
    page.eval("markSeen('writing'); markSeen('done'); drawSessions()")
    assert page.eval(dot) is None


def test_a_runs_dots_line_up_with_the_text_and_its_thread_runs_through_their_centres_between_them(page):
    page.eval(f"drawHistory({json.dumps(turn(['ls', 'cat src/rates.py', 'pytest -q']))})")
    page.wait_for("Boolean(document.querySelector('#log .turn > summary'))")
    ui.click(page, "#log .turn > summary")
    page.wait_for("document.querySelector('#log .turn').open")
    geometry = page.eval("""(() => {
      const px = (node, pseudo, key) => parseFloat(getComputedStyle(node, pseudo)[key]);
      const steps = [...document.querySelectorAll('#log .turn .work.cmds > .step')];
      return {text: document.querySelector('#log .turn > summary').getBoundingClientRect().left,
              steps: steps.map(s => {
                const r = s.getBoundingClientRect(), dot = [px(s, '::before', 'left'), px(s, '::before', 'top')];
                const after = getComputedStyle(s, '::after').content === 'none' ? null
                  : [px(s, '::after', 'left'), px(s, '::after', 'width'), px(s, '::after', 'top'),
                     r.height - px(s, '::after', 'bottom')];
                return {left: r.left, top: r.top, dot, size: px(s, '::before', 'width'), after,
                        cmd: s.querySelector('.cmd').getBoundingClientRect().left};
              })};
    })()""")
    steps = geometry["steps"]
    assert len(steps) == 3
    for s, below in zip(steps, steps[1:] + [None]):
        # the dot starts where the text above starts, not in the margin, and the command sits right of it
        assert s["left"] + s["dot"][0] == geometry["text"]
        assert s["cmd"] >= s["left"] + s["dot"][0] + s["size"] + 8
        if below is None:
            assert s["after"] is None                 # nothing hangs below the last one
            continue
        left, width, top, bottom = s["after"]
        assert left + width / 2 == s["dot"][0] + s["size"] / 2
        # from this dot's lower edge to the next one's upper edge: never through a dot, which may be pulsing
        assert top == s["dot"][1] + s["size"]
        assert abs(s["top"] + bottom - (below["top"] + below["dot"][1])) < 0.5


def test_a_projects_buttons_sit_at_the_right_of_its_line_not_beside_its_name(page):
    page.eval("""(() => {
      view.overview.projects = [{path: '/work/app', name: 'app', sessions: [], count: 0}];
      drawSessions();
      document.querySelector('#project-list .proj-head').focus();   // as a pointer over it does, it shows them
    })()""")
    head, name, tools = page.eval("""(() => {
      const h = document.querySelector('#project-list .proj-head');
      return [h, h.querySelector('.name'), h.querySelector('.tools')].map(n => {
        const r = n.getBoundingClientRect(); return [r.left, r.right]; });
    })()""")
    assert tools[0] > name[1] + 40
    assert head[1] - tools[1] < 8


def test_a_session_with_a_draft_shows_a_pen_and_comes_first_among_the_ones_without_a_dot(page):
    now = 1764400000
    page.eval(f"""(() => {{
      const row = (id, busy = false) => ({{id, title: id, busy, updated: {now}, asked: {now}}});
      seen.b = {now} - 100;                                    // finished since it was looked at: a green dot
      drafts.c = 'Half a thought';
      drafts.x = 'typed while it works';
      view.overview.projects = [{{path: '/work/app', name: 'app', count: 5,
                                  sessions: [row('x', true), row('a'), row('b'), row('c'), row('d')]}}];
      view.folded = new Set();
      drawSessions();
    }})()""")
    order = "[...document.querySelectorAll('#project-list .row .name')].map(n => n.textContent)"
    marks = ("Object.fromEntries([...document.querySelectorAll('#project-list .row')].map(r => "
             "[r.querySelector('.name').textContent, r.querySelector('.dot, .draft')?.getAttribute('class') || '']))")
    # status wins over recency: working, unread completion, draft, then quiet sessions
    assert page.eval(order) == ["x", "b", "c", "a", "d"]
    assert page.eval(marks) == {"x": "dot working", "c": "i draft", "a": "", "b": "dot unread", "d": ""}
    # the pen sits in the dot's place, left of the title
    assert page.eval("(() => { const row = [...document.querySelectorAll('#project-list .row')][2]; "
                     "return row.querySelector('.draft').getBoundingClientRect().right "
                     "<= row.querySelector('.name').getBoundingClientRect().left; })()")
    # typing in an open session moves it up as the first character comes, and back as the last one goes
    page.eval("view.session = 'd'; input.value = 'Next'; keepDraft()")
    assert page.eval(order) == ["x", "b", "c", "d", "a"]
    page.eval("input.value = '   '; keepDraft()")             # only spaces: nothing to come back to
    assert page.eval(order) == ["x", "b", "c", "a", "d"]
    assert page.eval(marks)["d"] == ""


def test_working_sessions_stay_together_when_another_finishes_or_is_reviewed(page):
    page.eval("""(() => {
      const row = (id, busy = false) => ({id, title: id, busy, updated: 100, asked: 100});
      seen.done = 0;
      view.overview.projects = [{path: '/work/app', name: 'app', count: 4,
        sessions: [row('quiet'), row('first', true), row('done'), row('second', true)]}];
      view.folded = new Set();
      drawSessions();
    })()""")
    order = "[...document.querySelectorAll('#project-list .row .name')].map(n => n.textContent)"
    assert page.eval(order) == ["first", "second", "done", "quiet"]
    page.eval("view.overview.projects[0].sessions[1].busy = false; seen.first = 0; drawSessions()")
    assert page.eval(order) == ["second", "first", "done", "quiet"]
    page.eval("markSeen('first', 100); drawSessions()")
    assert page.eval(order) == ["second", "done", "quiet", "first"]
    page.eval("markSeen('done', 100); drawSessions()")
    assert page.eval(order) == ["second", "quiet", "first", "done"]


def test_models_rows_wear_brand_marks_and_keep_lesser_actions_out_of_sight(page):
    from freehand import connections
    from freehand.runtime import auth, providers
    auth.Store().set_api_key("OPENROUTER_API_KEY", "fixture-only")
    connections.mutate({"operation": "save", "name": "OpenRouter", "default": True, "config": {
        "provider": providers.CHAT, "api_base": "https://openrouter.ai/api/v1", "api_key_env": "OPENROUTER_API_KEY",
        "model": "a/b"}})
    page.eval("void openSettings('account')")
    page.wait_for("document.querySelectorAll('#dialog .model-conn').length === 2")
    # a quiet tile for the brand's mark (its initial until the mark is known), not a letter on a coloured tint
    assert page.eval("[...document.querySelectorAll('#dialog .svc-mark')]"
                     ".every(m => !m.style.getPropertyValue('--tint'))")
    # every service offered has a mark to show under the name the icon catalog gives it: none is left a letter
    from freehand import modelicons
    assert modelicons.icon_for(page.eval("serviceBrand('copilot')")) == "githubcopilot"
    # make default waits for the row to be pointed at or reached by keyboard
    hidden = page.eval("[...document.querySelectorAll('#dialog .model-conn .reveal')]"
                       ".map(b => [b.textContent, getComputedStyle(b).opacity])")
    assert hidden == [["Make default", "0"]]
    page.eval("document.querySelector('#dialog .model-conn .reveal').focus()")
    page.wait_for("getComputedStyle(document.activeElement).opacity === '1'")


def test_a_newcomer_adds_a_service_by_picking_it_and_pasting_its_key(page, monkeypatch):
    from freehand import connections
    from freehand.runtime import auth
    monkeypatch.setattr("freehand.ui._fetch_models", lambda cfg: [])
    page.eval("void openSettings('account')")
    # nothing works yet: what new conversations would use says so, and the services are there to pick from
    page.wait_for("Boolean(document.querySelector('#dialog .service-tile[data-service=openai]'))")
    assert "Needs an API key" in page.eval("document.querySelector('#dialog .models-hero').textContent")
    assert page.eval("document.querySelector('#dialog .service-tile').dataset.service") == "chatgpt"
    page.eval("document.querySelector('#dialog .service-tile[data-service=openai]').click()")
    page.wait_for("Boolean(document.querySelector('#dialog input[type=password]'))")
    page.eval("document.querySelector('#dialog input[type=password]').value = 'sk-fixture-only'; "
              "[...document.querySelectorAll('#dialog button.ink')].find(b => b.textContent === 'Add connection')"
              ".click()")
    # the install's own OpenAI connection is finished, not doubled, and opens on what to choose next
    page.wait_for("Boolean(document.querySelector('#dialog .model-conn.open'))")
    assert len(connections.overview()["items"]) == 1
    assert auth.Store().api_keys()["OPENAI_API_KEY"] == "sk-fixture-only"
    page.wait_for("document.querySelector('#dialog .models-hero .status').textContent.endsWith('Ready')")
    rows = page.eval("[...document.querySelectorAll('#dialog .conn-sub .what b')].map(b => b.textContent)")
    assert rows == ["API key", "Model", "Connection check", "Model list", "Thinking"]
    assert page.eval("[...document.querySelectorAll('#dialog .conn-links button')].map(b => b.textContent)") \
        == ["Advanced settings"]


def test_a_local_server_and_a_custom_endpoint_are_really_connected(page, monkeypatch):
    """The two non-key tiles are not shells: Ollama's address is saved with no key and its models are read from
    it; a custom endpoint keeps its address, protocol and key, the key under a variable of its own."""
    import http.server
    import threading
    from freehand import ui as model_ui
    from freehand import connections
    from freehand.runtime import auth

    class Models(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"object": "list", "data": [{"id": "llama-local-a"}, {"id": "qwen-local-b"}]}'
            self.send_response(200 if self.path.endswith("/models") else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    local = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Models)
    threading.Thread(target=local.serve_forever, daemon=True).start()
    address = f"http://127.0.0.1:{local.server_address[1]}/v1"
    fetch = model_ui._fetch_models
    monkeypatch.setattr(model_ui, "_fetch_models", lambda cfg: fetch(cfg) if cfg["api_base"] == address else [])
    try:
        page.eval("void openSettings('account', 'ollama')")
        page.wait_for("Boolean(document.querySelector('#dialog input[type=url]'))")
        assert not page.eval("Boolean(document.querySelector('#dialog input[type=password]'))")   # no key asked
        page.eval(f"document.querySelector('#dialog input[type=url]').value = {address!r}; "
                  "[...document.querySelectorAll('#dialog button.ink')].find(b => b.textContent === 'Add connection')"
                  ".click()")
        # its models come from the server on this computer; the first is chosen, and then it is the default
        page.wait_for("document.querySelector('#dialog .models-hero .status').textContent.startsWith('Ollama')")
        page.wait_for("[...document.querySelectorAll('#dialog .conn-sub select option')]"
                      ".some(o => o.value === 'qwen-local-b')")
        overview = connections.overview()
        made = next(p for p in overview["items"] if p["name"].startswith("Ollama"))
        assert made["config"]["api_base"] == address and made["config"]["auth"] == "none"
        assert made["credential"]["ready"] and made["config"]["model"] == "llama-local-a"
        assert overview["active"] == made["id"]

        page.eval("void openSettings('account', 'custom')")
        page.wait_for("Boolean(document.querySelector('#dialog input[aria-label=Address]'))")
        page.eval("document.querySelector('#dialog input[aria-label=Name]').value = 'Team proxy'; "
                  "document.querySelector('#dialog input[aria-label=Address]').value = 'https://proxy.example/v1'; "
                  "document.querySelector('#dialog input[type=password]').value = 'sk-fixture-only'; "
                  "[...document.querySelectorAll('#dialog .seg button')].find(b => b.textContent === 'Anthropic')"
                  ".click(); "
                  "[...document.querySelectorAll('#dialog button.ink')].find(b => b.textContent === 'Add connection')"
                  ".click()")
        page.wait_for("[...document.querySelectorAll('#dialog .model-conn b')]"
                      ".some(b => b.textContent === 'Team proxy')")
        team = next(p for p in connections.overview()["items"] if p["name"] == "Team proxy")
        assert team["config"]["api_base"] == "https://proxy.example/v1"
        assert team["config"]["provider"] == "anthropic" and team["config"]["auth"] == "api_key"
        assert team["config"]["api_key_env"].startswith("FREEHAND_CONNECTION_")
        assert auth.Store().api_keys()[team["config"]["api_key_env"]] == "sk-fixture-only"
    finally:
        local.shutdown()


def test_a_gateway_is_not_taken_for_the_service_its_endpoint_once_named(page):
    from freehand import session as settings
    from freehand.runtime import providers
    for key, value in {"provider": providers.CHAT, "api_base": "https://openrouter.ai/api/v1",
                       "api_key_env": "OPENROUTER_API_KEY", "model": "acme-dev-anthropic-claude-opus-5-5",
                       "gateway": {"api_base": "http://127.0.0.1:9/v1", "api_key_env": "GATEWAY_API_KEY"}}.items():
        settings.save_setting(key, value)
    page.eval("void openSettings('account')")
    page.wait_for("Boolean(document.querySelector('#dialog .models-hero b'))")
    # the model as people say it, the gateway's word for its source beside the connection's name
    assert page.eval("document.querySelector('#dialog .models-hero b').textContent") == "Claude Opus 5.5"
    hero = "document.querySelector('#dialog .models-hero %s')"
    assert page.eval(hero % "b" + ".title") == "acme-dev-anthropic-claude-opus-5-5"
    assert page.eval(hero % ".status" + ".textContent").startswith("Gateway · acme")


def test_a_project_shows_a_closed_folder_when_folded_and_an_open_one_when_open(page):
    page.eval("""(() => {
      view.overview.projects = [{path: '/work/app', name: 'app', sessions: [], count: 0},
                                {path: '/work/site', name: 'site', sessions: [], count: 0}];
      view.folded = new Set(['/work/site']);
      drawSessions();
    })()""")
    marks = "[...document.querySelectorAll('#project-list .proj-head')].map(h => " \
            "[h.querySelector('.name').textContent, h.firstElementChild.querySelector('path').getAttribute('d')])"
    opened, closed = page.eval("[ICONS.folderOpen, ICONS.folder]")
    assert page.eval(marks) == [["app", opened], ["site", closed]]
    assert page.eval("document.querySelector('#project-list .proj-head').firstElementChild"
                     ".classList.contains('fold-mark')")
    ui.click(page, "#project-list .proj-head")                  # folding it closes the folder
    assert page.eval(marks) == [["app", closed], ["site", closed]]
    ui.click(page, "#project-list .proj-head")
    assert page.eval(marks)[0] == ["app", opened]


def test_a_menu_opened_while_the_new_session_page_is_drawn_again_stays_open(page):
    # A project chosen draws the page at once and again when it has loaded; a menu opened in between stays open.
    page.eval("pickModelAndEffort()")
    page.wait_for("Boolean(document.querySelector('.pop.models'))")
    page.eval("document.querySelector('.pop.models input').focus(); clearSession(true)")
    assert page.eval("Boolean(document.querySelector('.pop.models'))")
    assert page.eval("document.activeElement === document.querySelector('.pop.models input')")
    page.eval("closeMenus(); clearSession(true)")
    assert page.eval("document.activeElement.id") == "input"


def test_small_things_of_dialogs_and_settings_read_as_the_rest_does(page):
    # a dialog's title is a sentence, as every other one is
    page.eval("void confirmRewind(view.session, 0)")
    page.wait_for("Boolean(document.querySelector('#rewind-title'))")
    assert page.eval("document.querySelector('#rewind-title').textContent") == "Confirm undo"
    page.eval("dialog.close()")
    ui.click(page, "#settings")
    page.wait_for("dialog.open")
    try:
        # a page's first section is not named after the page
        page.eval("document.querySelector('#dialog nav button[data-tab=\"appearance\"]').click()")
        page.wait_for("[...document.querySelectorAll('#dialog .card')].some(r => r.textContent.startsWith('Theme'))")
        heads = page.eval("[...document.querySelectorAll('#dialog :is(h1, h2, h3)')].map(h => h.textContent)")
        assert heads.count("Appearance") == 1 and "Theme and spacing" in heads, heads
        # with nothing spent, the card says so in words alone: no dashed box inside it up against the total
        page.eval("document.querySelector('#dialog nav button[data-tab=\"usage\"]').click()")
        page.wait_for("Boolean(document.querySelector('#dialog .usage-empty'))")
        assert page.eval("getComputedStyle(document.querySelector('#dialog .usage-empty')).borderTopStyle") == "none"
    finally:
        page.eval("dialog.close()")


def test_the_find_bar_has_one_close_and_its_buttons_are_drawn_like_the_rest(page):
    page.eval(f"drawHistory({json.dumps(turn(['ls'], changed=False))})")
    page.wait_for("Boolean(document.querySelector('#log .turn > summary'))")
    page.eval("openFind()")
    page.call("Input.insertText", {"text": "convert"})
    assert page.eval("['findprev', 'findnext', 'findclose'].every(id => $(id).querySelector('svg.i')"
                     " && !$(id).textContent.trim() && $(id).getAttribute('aria-label'))")
    # where a search field's own ✕ would be there is none: a click there clears nothing
    spot = page.eval("(() => { const r = $('findtext').getBoundingClientRect();"
                     " return {x: r.right - 10, y: r.top + r.height / 2}; })()")
    for kind in ("mousePressed", "mouseReleased"):
        page.call("Input.dispatchMouseEvent", {"type": kind, "button": "left", "clickCount": 1, **spot})
    assert page.eval("$('findtext').value") == "convert"
    ui.click(page, "#findclose")
    assert page.eval("$('findbar').hidden")


def test_a_list_that_goes_on_past_its_edge_fades_there_instead_of_ending_on_half_a_row(page):
    def edges(node):
        return page.eval(f"(() => {{ const n = {node}; return [n.classList.contains('more-up'),"
                         " n.classList.contains('more-down'), n.scrollHeight > n.clientHeight]; })()")

    def fade(node, edge):
        return page.eval(f"(() => {{ const s = getComputedStyle({node}, '::{edge}');"
                         " return [s.position, s.pointerEvents, s.backgroundImage.startsWith('linear-gradient')]; })()")

    page.set_viewport(1200, 640)
    page.eval("void help()")
    lst = "document.querySelector('#dialog .list')"
    page.wait_for(f"Boolean({lst}) && {lst}.classList.contains('more-down')")
    try:
        assert edges(lst) == [False, True, True] and fade(lst, "after") == ["sticky", "none", True]
        page.eval(f"{lst}.scrollTop = {lst}.scrollHeight")
        page.wait_for(f"!{lst}.classList.contains('more-down')")
        assert edges(lst) == [True, False, True] and fade(lst, "before") == ["sticky", "none", True]
    finally:
        page.eval("dialog.close()")
    page.eval("input.focus()")
    page.call("Input.insertText", {"text": "/"})
    page.wait_for("!$('popup').hidden && $('popup').classList.contains('more-down')")
    assert edges("$('popup')") == [False, True, True]
    page.call("Input.insertText", {"text": "rew"})          # a list that fits has no more to promise
    page.wait_for("!$('popup').hidden && $('popup').children.length < 3")
    page.wait_for("!$('popup').classList.contains('more-down')")
    assert edges("$('popup')") == [False, False, False]
    page.eval("setInput('')")
