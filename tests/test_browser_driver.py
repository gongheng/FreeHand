"""A broken browser should fail before an entire shard, without leaving child processes behind."""
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import test_web_e2e as e2e


def test_browser_connects(chrome_binary):
    page = e2e.CDPPage(chrome_binary)
    try:
        print('Browser version:', page.call('Browser.getVersion')['product'])
        pages = [t for t in page.call('Target.getTargets')['targetInfos'] if t['type'] == 'page']
        assert len(pages) == 1
        assert page.eval("location.href === 'about:blank' && document.readyState === 'complete'")
        assert page.eval('1 + 1') == 2
    finally:
        page.close()


@pytest.mark.parametrize('failed', ['connect', 'Runtime.enable', 'Page.enable', 'Log.enable', 'Emulation.setEmulatedMedia'])
def test_initialization_failures_close_browser_and_remove_profile(tmp_path, monkeypatch, failed):
    profile = tmp_path / 'profile'
    profile.mkdir()
    proc, ws = Mock(), Mock()
    monkeypatch.setattr(e2e.tempfile, 'mkdtemp', lambda **kwargs: str(profile))
    monkeypatch.setattr(e2e.subprocess, 'Popen', lambda *args, **kwargs: proc)
    monkeypatch.setattr(e2e.CDPPage, '_wait_ws_url', lambda self: 'ws://fake')

    def connect(*args, **kwargs):
        if failed == 'connect':
            raise TimeoutError('connection failed')
        return ws

    def call(self, method, params=None):
        if method == failed:
            raise TimeoutError('initialization failed')

    monkeypatch.setattr(e2e, 'wsclient', SimpleNamespace(WebSocket=connect))
    monkeypatch.setattr(e2e.CDPPage, 'call', call)
    page = object.__new__(e2e.CDPPage)
    with pytest.raises(TimeoutError):
        page.__init__('/fake/chrome')
    proc.terminate.assert_called_once()
    proc.wait.assert_called_once_with(timeout=5)
    if failed != 'connect':
        ws.close.assert_called_once()
    assert not profile.exists() and page not in e2e.CDPPage.live


def test_driver_creates_one_blank_tab_without_waiting_for_a_startup_window(tmp_path, monkeypatch):
    import io

    page = object.__new__(e2e.CDPPage)
    page.user_dir = str(tmp_path)
    (tmp_path / 'DevToolsActivePort').write_text('1234\n')
    page.proc = Mock()
    urlopen = Mock(return_value=io.BytesIO(b'{"webSocketDebuggerUrl": "ws://test"}'))
    monkeypatch.setattr(e2e.urllib.request, 'urlopen', urlopen)
    assert page._wait_ws_url() == 'ws://test'
    urlopen.assert_called_once()
    request = urlopen.call_args.args[0]
    assert request.get_method() == 'PUT'
    assert request.full_url == 'http://127.0.0.1:1234/json/new?about:blank'


@pytest.mark.parametrize('status', [200, 204])
def test_first_navigation_is_not_replayed(chrome_binary, status):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == '/':
                calls.append(self.path)
            self.send_response(status)
            self.send_header('Content-Type', 'text/html')
            self.end_headers()
            if status == 200:
                self.wfile.write(b'<main id="app">loaded</main>')

    with closing(e2e.CDPPage(chrome_binary)) as page, ThreadingHTTPServer(('127.0.0.1', 0), Handler) as httpd:
        worker = Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        try:
            url = f'http://127.0.0.1:{httpd.server_port}/'
            if status == 204:
                # A server response can also yield ERR_ABORTED. Never hide it behind a retry.
                with pytest.raises(AssertionError, match='net::ERR_ABORTED'):
                    page.navigate(url)
            else:
                page.navigate(url)
                assert page.eval('document.body.textContent') == 'loaded'
        finally:
            httpd.shutdown()
            worker.join()
    assert calls == ['/']


def test_navigation_error_is_reported_before_waiting_for_the_app():
    page = object.__new__(e2e.CDPPage)
    page.call = Mock(return_value={'errorText': 'net::ERR_ABORTED'})
    page.wait_for = Mock()
    with pytest.raises(AssertionError, match='net::ERR_ABORTED'):
        page.navigate('http://127.0.0.1/')
    page.wait_for.assert_not_called()


def test_noisy_chrome_cannot_block_before_publishing_its_port(monkeypatch):
    import subprocess
    import sys

    launch = subprocess.Popen

    def noisy_process(args, **kwargs):
        return launch([sys.executable, '-c', 'import sys; sys.stderr.write("x" * 1048576)'], **kwargs)

    def wait_for_exit(page):
        # A pipe with no reader will fill before this child can exit.
        assert page.proc.wait(timeout=5) == 0
        raise RuntimeError('exited before publishing port')

    monkeypatch.setattr(e2e.subprocess, 'Popen', noisy_process)
    monkeypatch.setattr(e2e.CDPPage, '_wait_ws_url', wait_for_exit)
    with pytest.raises(RuntimeError, match='exited before publishing port'):
        object.__new__(e2e.CDPPage).__init__('fake')


def test_cdp_timeout_names_method_without_retrying_or_capturing_on_broken_connection(tmp_path):
    page = object.__new__(e2e.CDPPage)
    page.seq = 0
    page.proc = Mock()
    page.proc.poll.return_value = None
    page.ws = Mock()
    page.ws.recv_json.side_effect = TimeoutError('timed out')
    with pytest.raises(TimeoutError, match='CDP Runtime.enable.*running') as error:
        page.call('Runtime.enable', {'value': 'private payload'})
    assert 'private payload' not in str(error.value)
    page.capture_failure(tmp_path, 'failure')
    page.ws.send_json.assert_called_once()
    assert not list(tmp_path.iterdir())


def test_pointer_rechecks_after_hover_without_replaying_the_click(chrome_binary):
    from browser_ui import click

    with closing(e2e.CDPPage(chrome_binary)) as page:
        page.eval("""document.body.innerHTML = '<button>Move on hover</button>';
            window.presses = [];
            const button = document.querySelector('button');
            button.addEventListener('pointerenter', () => button.style.marginLeft = '240px', {once: true});
            document.addEventListener('pointerdown', e => presses.push(e.target.tagName));
            button.addEventListener('click', () => presses.push('clicked')); true""")
        click(page, 'button')
        assert page.eval('presses') == ['BUTTON', 'clicked']
        page.call('Input.dispatchMouseEvent', {'type': 'mouseMoved', 'x': 0, 'y': 0})
        page.eval("button.addEventListener('pointerenter', () => button.disabled = true, {once: true})")
        with pytest.raises(AssertionError, match='disabled'):
            click(page, 'button')
        assert page.eval('presses') == ['BUTTON', 'clicked']
