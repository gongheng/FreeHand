import argparse
import hashlib
import os
from pathlib import Path
import warnings

import pytest


def shard(value):
    try:
        index, count = (int(part) for part in value.split("/"))
        if 1 <= index <= count:
            return index, count
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("shard must be INDEX/COUNT with 1 <= INDEX <= COUNT")


def pytest_addoption(parser):
    parser.addoption("--suite", choices=("all", "core", "browser"), default="all",
                     help="Run all tests, non-browser tests, or real-browser tests")
    parser.addoption("--shard", type=shard, help="Run one deterministic shard, e.g. 1/3")
    parser.addoption("--require-browser", action="store_true", help="Fail instead of skipping missing browser tests")


@pytest.hookimpl(tryfirst=True)
def pytest_collection_modifyitems(config, items):
    suite, partition = config.getoption("--suite"), config.getoption("--shard")
    selected, deselected = [], []
    for item in items:
        if "chrome_binary" in item.fixturenames:
            item.add_marker(pytest.mark.browser)
        browser = item.get_closest_marker("browser") is not None
        keep = suite == "all" or browser == (suite == "browser")
        if keep and partition:
            index, count = partition
            bucket = int.from_bytes(hashlib.sha256(item.nodeid.encode()).digest()[:8], "big") % count
            keep = bucket == index - 1
        (selected if keep else deselected).append(item)
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = selected


@pytest.fixture
def chrome_binary():
    # The dependency follows a page fixture when another module imports or renames it.
    from test_web_e2e import _find_chrome
    chrome = _find_chrome()
    if not chrome:
        pytest.skip("Chrome/Chromium not installed")
    return chrome


def pytest_sessionstart(session):
    # A shell without job control starts a background job (`pytest &`) with SIGINT ignored, and every process the
    # tests start would inherit that: the tests that interrupt one would then wait for an exit that never comes.
    import signal
    if signal.getsignal(signal.SIGINT) is signal.SIG_IGN:
        signal.signal(signal.SIGINT, signal.default_int_handler)
    if session.config.getoption("--require-browser"):
        from test_web_e2e import _find_chrome
        if not _find_chrome():
            raise pytest.UsageError("UI tests require Chrome/Chromium. Install it or set FREEHAND_CHROME.")


def pytest_sessionfinish(session, exitstatus):
    session.config._freehand_exit_status = int(exitstatus)


@pytest.hookimpl(trylast=True)
def pytest_unconfigure(config):
    """A test that fails with the interface still running leaves prompt_toolkit waiting for a key on a thread of
    asyncio's pool. On Windows that wait is not interruptible and Python joins the pool before it exits, so the run
    would report its results and then never end. The reports are written by now; leave at once."""
    import sys
    import threading
    waiting = [t for t in threading.enumerate() if t.name.startswith("asyncio_")]
    if os.name == "nt" and waiting and hasattr(config, "_freehand_exit_status"):
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(config._freehand_exit_status)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    directory = os.environ.get("FREEHAND_UI_ARTIFACTS")
    if report.failed and directory:
        from test_web_e2e import CDPPage
        for index, page in enumerate(CDPPage.live):
            try:
                page.capture_failure(directory, f"{item.nodeid}-{index}")
            except Exception as error:
                warnings.warn(f"Could not capture UI failure artifacts: {type(error).__name__}")


@pytest.fixture(autouse=True)
def windows_test_runner(monkeypatch):
    """What a test runner on Windows lacks: a console (prompt_toolkit asks for the real one whenever an output is
    not handed to it, as patch_stdout does), and a $SHELL, without which a terminal opens PowerShell where the tests
    type sh."""
    if os.name != "nt":
        return
    from prompt_toolkit.output import DummyOutput

    from freehand.runtime import osutil
    monkeypatch.setattr("prompt_toolkit.output.defaults.create_output", lambda *args, **kwargs: DummyOutput())
    bash = osutil.find_bash()
    if bash:
        monkeypatch.setenv("SHELL", bash)


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    """Never read or write the real ~/.freehand (a real sign-in must not reach the fake servers)."""
    home = tmp_path / "freehand-home"
    monkeypatch.setenv("FREEHAND_HOME", str(home))
    monkeypatch.delenv("FREEHAND_AUTH_BASE", raising=False)
    for key in ("COPILOT_GITHUB_TOKEN", "GH_TOKEN", "GITHUB_TOKEN", "FREEHAND_COPILOT_PYTHON"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)      # tests talk to fake servers only
    # naming a session takes a model call of its own, which scripted fake servers do not expect; tests of it turn it on
    monkeypatch.setattr("freehand.session.auto_titles", lambda: False)
    # nor a model list fetched ahead of a picker (the tests of it turn it on); each test starts with none kept
    monkeypatch.setattr("freehand.ui.WARM", False)
    # nor the model catalog, which is a public address and not a fake server (the tests of it turn it on)
    monkeypatch.setattr("freehand.session.CATALOG_AUTO", False)
    monkeypatch.setattr("freehand.ui._models_seen", {})
    # a first command waits two seconds for the files' snapshot and then runs without one. How fast the machine is
    # must not decide whether a test about undo or /diff has a checkpoint (the tests of the limit set it)
    monkeypatch.setattr("freehand.snapshots.TOOL_WAIT_S", 30.0)
    return home


@pytest.fixture()
def default_profile(tmp_path_factory, monkeypatch, isolated_home):
    """Exercise shared personal skills without ever touching the developer's home directory."""
    profile = tmp_path_factory.mktemp("profile")
    # Chrome on macOS can hang on its first navigation if it inherits a synthetic HOME.
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: profile))
    monkeypatch.setenv("FREEHAND_HOME", str(profile / ".freehand"))
    return profile / ".freehand"
