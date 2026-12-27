"""Paged web history must agree with the unpaged journal, including after a rewind."""
import json
from pathlib import Path

import test_server
from freehand import control, session

client = test_server.client


def append(d, *events):
    with (d / 'log' / 'journal.jsonl').open('a', encoding='utf-8') as stream:
        for event in events:
            stream.write(json.dumps(event) + '\n')


def test_history_windows_match_full_replay_and_extend_the_cached_index(client, tmp_path, monkeypatch):
    d = session.create(tmp_path, interactive=True)
    (d / 'log').mkdir(exist_ok=True)
    (d / 'images').mkdir()
    for i in range(1, 84):
        (d / 'images' / f'{i:04d}.png').touch()
    for i in range(80):
        append(d, dict(kind='user', ts=i, text=f'Question {i}', images=1),
               dict(kind='user', ts=i + .1, text='Also this', queued=True), dict(kind='assistant', text='Answer'))
    append(d, dict(kind='rewind', users=74), dict(kind='user', ts=81, text='Replacement', images=1))
    url = f'/api/sessions/{d.name}?history=recent'
    expected = control.history(d)
    status, page = client.request(url)
    assert status == 200 and 0 < len(page['history']) < len(expected)
    assert page['history'][-1]['pictures'] == ['0081.png']
    assert page['history'][-1]['n'] == 74
    assert len(page['previews']) == page['history'][0]['n']
    assert page['previews'][0]['text'] == 'Question 0'
    older = page['older']
    sent_url = f'/api/sessions/{d.name}?history=sent'
    assert client.request(sent_url)[0] == 400
    combined = page['history']
    while page['older']:
        assert page['history'][0]['type'] == 'user' and 'n' in page['history'][0]
        cursor = '&before=' + page['older']
        status, page = client.request(url + cursor)
        assert status == 200
        sent = [event['text'] for event in page['history'] if event['type'] == 'user']
        assert client.request(sent_url + cursor) == (200, {'sent': sent, 'older': page['older']})
        combined = page['history'] + combined
    assert combined == expected
    assert client.request(url.split('?')[0])[1]['history'] == expected
    assert client.request(url + '&before=invalid')[0] == 400

    # An append must not reparse the old prefix, including on an A -> B -> A switch.
    original = json.loads
    reads = []

    def tracked(raw, *args, **kwargs):
        event = original(raw, *args, **kwargs)
        if isinstance(event, dict) and 'kind' in event:
            reads.append(event['kind'])
        return event

    monkeypatch.setattr(json, 'loads', tracked)
    assert client.request(url)[1]['history'][-1]['text'] == 'Replacement'
    assert not reads
    append(d, dict(kind='assistant', text='Newest reply'))
    assert client.request(url)[1]['history'][-1]['text'] == 'Newest reply'
    assert reads == ['assistant']
    append(d, dict(kind='rewind', users=1), dict(kind='user', text='Again', ts=100, images=1))
    assert client.request(url + '&before=' + older)[0] == 409
    assert client.request(sent_url + '&before=' + older)[0] == 409
    assert client.request(url)[1]['history'] == control.history(d)
    journal = d / 'log' / 'journal.jsonl'
    journal.write_text(json.dumps(dict(kind='user', text='New file')) + '\n')
    assert client.request(url)[1]['history'] == control.history(d)


def test_pages_count_all_original_image_slots_across_a_rewind(tmp_path):
    index = control.HistoryIndex()
    index.TURNS = 1
    (tmp_path / 'log').mkdir()
    images = tmp_path / 'images'
    images.mkdir()
    for i in range(2, 9):
        (images / f'{i:04d}.png').touch()
    (images / 'legacy.png').touch()
    append(tmp_path, dict(kind='user', text='Missing', images=1),
           dict(kind='user', text='Shared', context_only=True, images=1),
           dict(kind='user', text='Queued', queued=True, images=1),
           dict(kind='user', text='Discarded', images=2),
           dict(kind='user', text='Discarded follow-up', queued=True, images=1),
           dict(kind='rewind', users=1),
           dict(kind='user', text='Replacement', images=1, ts=1),
           dict(kind='user', text='Follow-up', queued=True, images=1, ts=1),
           dict(kind='user', text='Text only', queued=True, ts=1))

    recent = index.page(tmp_path)
    assert recent['older'] and recent['history'][0]['n'] == 1
    assert [(e['text'], e['pictures']) for e in recent['history']] == [
        ('Replacement', ['0007.png']), ('Follow-up', ['0008.png']), ('Text only', [])]
    older = index.page(tmp_path, recent['older'])
    assert older['older'] is None
    assert [(e['text'], e.get('pictures')) for e in older['history']] == [
        ('Missing', []), ('Shared', None), ('Queued', ['0003.png'])]
    assert older['history'] + recent['history'] == control.history(tmp_path)


def test_only_visible_tool_outputs_are_read(client, tmp_path, monkeypatch):
    d = session.create(None, interactive=True)
    (d / 'log').mkdir(exist_ok=True)
    output = tmp_path / 'old.txt'
    output.write_text('$ demo\nold output')
    append(d, dict(kind='user', text='First'), dict(kind='tool_call', tool='bash', args='{}'),
           dict(kind='tool_result', tool='bash', output=str(output)))
    for i in range(60):
        append(d, dict(kind='user', text=f'Next {i}'))
    read = Path.read_text

    def watch(path, *args, **kwargs):
        assert path != output
        return read(path, *args, **kwargs)

    monkeypatch.setattr(Path, 'read_text', watch)
    status, page = client.request(f'/api/sessions/{d.name}?history=recent')
    assert status == 200 and page['older']
    status, sent = client.request(f'/api/sessions/{d.name}?history=sent&before=' + page['older'])
    assert status == 200 and sent['sent'][0] == 'First' and 'history' not in sent


def test_oversized_turn_stays_whole_and_incomplete_result_is_retried(tmp_path):
    index = control.HistoryIndex()
    (tmp_path / 'log').mkdir()
    journal = tmp_path / 'log' / 'journal.jsonl'
    append(tmp_path, dict(kind='user', text='Earlier'), dict(kind='assistant', text='First answer'),
           dict(kind='user', text='Long task'), dict(kind='assistant', text='x' * index.BYTES),
           dict(kind='tool_call', tool='bash', args='{}'))
    result = json.dumps(dict(kind='tool_result', tool='bash', exit_code=0))
    with journal.open('a') as f:
        f.write(result[:12])
    page = index.page(tmp_path)
    assert page['older'] and page['history'][0]['n'] == 1
    assert not page['history'][-1]['done']
    with journal.open('a') as f:
        f.write(result[12:] + '\n')
    page = index.page(tmp_path)
    assert page['history'][-1]['done']
    assert index.page(tmp_path, page['older'])['history'] + page['history'] == control.history(tmp_path)
