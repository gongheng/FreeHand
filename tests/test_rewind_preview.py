"""The confirmation previews only the files that the existing ownership-checked rewind can restore."""
import threading

import pytest

from freehand import session
from test_server import project as project_fixture

project = project_fixture


def conversation(client):
    session.set_trust(client.hub.cwd, True)
    sid = client.request('/api/sessions', {})[1]['id']
    return client.hub.controller(sid)


def message(c, text):
    commit = c.snaps.checkpoint(text)
    c.save_messages([*c.messages(), {'text': text, 'commit': commit, 'items': len(c.agent.items)}])
    c.agent.items.append(c.agent.provider.user([{'type': 'input_text', 'text': text}]))
    c.agent.journal('user', text=text)
    c.agent.save_transcript()
    c.mine()  # Fixture setup is not an external edit that should redraw the page during a click.
    return commit


def finish(c, commit):
    c.snaps.finish(commit, c.snaps.diff(commit, max_chars=0)['to'])


def preview(client, c, n=0):
    status, data = client.request(f'/api/sessions/{c.dir.name}/rewind-preview?n={n}')
    assert status == 200, data
    return data


def test_preview_lists_owned_files_and_counts_without_changing_anything(project):
    c = conversation(project)
    (c.cwd / 'notes.md').write_text('keep\nold\n')
    (c.cwd / 'removed.py').write_text('restore me\n')
    (c.cwd / 'personal.txt').write_text('before\n')
    commit = message(c, 'Revise the files')
    (c.cwd / 'notes.md').write_text('keep\nnew\n')
    (c.cwd / 'removed.py').unlink()
    (c.cwd / 'new.py').write_text('created\n')
    finish(c, commit)
    (c.cwd / 'personal.txt').write_text('my later edit\n')
    before = {path.name: path.read_bytes() for path in c.cwd.iterdir() if path.is_file()}
    checkpoints, items = c.snaps.entries(), list(c.agent.items)
    data = preview(project, c)
    files = {f['path']: f for f in data['files']}
    assert set(files) == {'notes.md', 'removed.py', 'new.py'}
    assert (files['notes.md']['added'], files['notes.md']['deleted']) == (1, 1)
    assert files['new.py']['status'] == 'A' and files['removed.py']['status'] == 'D'
    assert {path.name: path.read_bytes() for path in c.cwd.iterdir() if path.is_file()} == before
    assert c.snaps.entries() == checkpoints and c.agent.items == items
    status, data = project.request(f'/api/sessions/{c.dir.name}/rewind', {'n': 0, 'what': 'both'})
    assert status == 200 and data['files'] == 3
    assert (c.cwd / 'notes.md').read_text() == 'keep\nold\n'
    assert (c.cwd / 'removed.py').read_text() == 'restore me\n'
    assert not (c.cwd / 'new.py').exists()
    assert (c.cwd / 'personal.txt').read_text() == 'my later edit\n'


def test_preview_uses_the_selected_message_not_just_the_latest_turn(project):
    c = conversation(project)
    first = message(c, 'First')
    (c.cwd / 'first.txt').write_text('first\n')
    finish(c, first)
    second = message(c, 'Second')
    (c.cwd / 'second.txt').write_text('second\n')
    finish(c, second)
    assert {f['path'] for f in preview(project, c, 0)['files']} == {'first.txt', 'second.txt'}
    assert {f['path'] for f in preview(project, c, 1)['files']} == {'second.txt'}
    assert project.request(f'/api/sessions/{c.dir.name}/rewind-preview?n=2')[0] == 409


@pytest.mark.parametrize("separator", ["\u2028", "\u2029", "\x85", "\n"])
def test_rewind_matches_preview_when_a_message_contains_a_line_separator(project, separator):
    c = conversation(project)
    text = "First" + separator + "question"
    first = message(c, text)
    (c.cwd / "first.txt").write_text("one")
    finish(c, first)
    second = message(c, "Second")
    (c.cwd / "second.txt").write_text("two")
    finish(c, second)

    expected = {"first.txt", "second.txt"}
    assert {f["path"] for f in preview(project, c, 0)["files"]} == expected
    status, data = project.request(f"/api/sessions/{c.dir.name}/rewind", {"n": 0, "what": "both"})
    assert status == 200
    assert data["text"] == text
    assert data["files"] == len(expected)
    assert all(not (c.cwd / name).exists() for name in expected)
    assert c.asked_count() == len(c.asked()) == 0


def test_preview_conflict_still_allows_conversation_only(project):
    c = conversation(project)
    commit = message(c, 'Change a file')
    (c.cwd / 'changed.txt').write_text('model edit\n')
    finish(c, commit)
    (c.cwd / 'changed.txt').write_text('my later edit\n')
    data = preview(project, c)
    assert [(f['path'], f['conflict']) for f in data['files']] == [('changed.txt', True)] and not data.get('off')
    status, _ = project.request(f'/api/sessions/{c.dir.name}/rewind', {'n': 0, 'what': 'conversation'})
    assert status == 200
    assert (c.cwd / 'changed.txt').read_text() == 'my later edit\n'


def test_a_conflict_stops_the_rewind_until_forced_and_the_change_can_be_put_back(project):
    c = conversation(project)
    (c.cwd / 'changed.txt').write_text('start\n')
    message(c, 'Before')
    commit = message(c, 'Change a file')
    (c.cwd / 'changed.txt').write_text('model edit\n')
    finish(c, commit)
    (c.cwd / 'changed.txt').write_text('my later edit\n')
    at = f'/api/sessions/{c.dir.name}'
    status, data = project.request(at + '/rewind', {'n': 1, 'what': 'code'})
    assert status == 409 and 'changed after the agent edited it' in data['error']
    assert (c.cwd / 'changed.txt').read_text() == 'my later edit\n'
    assert project.request(at + '/put-back', {})[0] == 409
    status, data = project.request(at + '/rewind', {'n': 1, 'what': 'code', 'force': True})
    assert status == 200 and data['overwritten'] == ['changed.txt']
    assert (c.cwd / 'changed.txt').read_text() == 'start\n'
    status, data = project.request(at + '/put-back', {})
    assert status == 200 and [f['path'] for f in data['files']] == ['changed.txt']
    assert (c.cwd / 'changed.txt').read_text() == 'my later edit\n'
    assert 'put back their own changes to these files: changed.txt' in c.agent.notes[-1]


def test_preview_reports_missing_unfinished_and_busy_checkpoints(project):
    c = conversation(project)
    commit = message(c, 'Change a file')
    (c.cwd / 'changed.txt').write_text('edit\n')
    assert 'no recorded turn end' in preview(project, c)['off']
    c._last_snap = threading.Event()
    assert 'still being saved' in preview(project, c)['off']
    c._last_snap.set()
    finish(c, commit)
    other = conversation(project)
    other.busy = True
    try:
        data = preview(project, c)
        assert data['files'] == [] and 'Another conversation' in data['off']
    finally:
        other.busy = False
    c.save_messages([])
    assert 'No saved file checkpoint' in preview(project, c)['off']


def test_a_checkpoint_dropped_by_undo_is_not_offered_for_rewind(project):
    c = conversation(project)
    commit = message(c, 'Change a file')
    (c.cwd / 'changed.txt').write_text('agent edit\n')
    finish(c, commit)
    at = f'/api/sessions/{c.dir.name}'
    assert project.request(at + '/undo', {})[0] == 200
    (c.cwd / 'changed.txt').write_text('later edit\n')
    data = project.request(at + '/rewind-preview?n=0')[1]
    assert data['files'] == [] and 'No saved file checkpoint' in data['off']
    assert project.request(at + '/rewind', {'n': 0, 'what': 'code'})[0] == 409
    assert (c.cwd / 'changed.txt').read_text() == 'later edit\n'
