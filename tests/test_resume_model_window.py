"""A resumed session given --model takes the new model's context window, as a new session does."""
from __future__ import annotations

import json
import re

import pytest

from fakes import FakeResponses, call, say
from freehand import cli, session

BIG = "resume-window-big"
SMALL = "resume-window-small"


@pytest.fixture
def two_windows(monkeypatch):
    monkeypatch.setattr(session, "CONTEXT_WINDOWS", {**session.CONTEXT_WINDOWS, BIG: 500_000, SMALL: 272_000})


def test_apply_run_overrides_takes_the_new_models_window(two_windows, isolated_home):
    config = {"model": BIG, "provider": "openai-responses", "context_window": 500_000, "reasoning_effort": "medium",
              "model_defaults": {}, "model_options": {}}
    session.apply_run_overrides(config, {"model": SMALL})
    assert config["model"] == SMALL and config["context_window"] == 272_000


def test_apply_run_overrides_keeps_a_configured_window_for_the_model(two_windows, isolated_home):
    config = {"model": BIG, "provider": "openai-responses", "context_window": 500_000, "reasoning_effort": "medium",
              "model_defaults": {}, "model_options": {SMALL: {"context_window": 120_000}}}
    session.apply_run_overrides(config, {"model": SMALL})
    assert config["context_window"] == 120_000


def test_apply_run_overrides_effort_alone_keeps_the_window(two_windows, isolated_home):
    config = {"model": BIG, "provider": "openai-responses", "context_window": 500_000, "reasoning_effort": "medium",
              "model_defaults": {}, "model_options": {}}
    session.apply_run_overrides(config, {"reasoning_effort": "high"})
    assert config["context_window"] == 500_000 and config["reasoning_effort"] == "high"


def test_effort_only_resume_preserves_an_explicit_level(monkeypatch, isolated_home):
    monkeypatch.setattr(session, "model_efforts", lambda config: ["low", "medium", "high"])
    config = {"model": BIG, "reasoning_effort": "medium", "context_window": 500_000}
    session.apply_run_overrides(config, {"reasoning_effort": "max"})
    assert config == {"model": BIG, "reasoning_effort": "max", "context_window": 500_000}


def test_print_resume_with_model_sends_the_new_models_window(tmp_path, monkeypatch, capsys, two_windows):
    # The harness status note, which carries "context N / WINDOW tokens", follows the bash call of the resumed turn.
    srv = FakeResponses([[call("bash", 1, command="true")], [say("first done")],
                         [call("bash", 2, command="true")], [say("second done")]])
    try:
        session.save_setting("api_base", srv.url)
        monkeypatch.chdir(tmp_path)
        assert cli.main(["--model", BIG, "-p", "first task"]) == 0
        found = session.for_cwd(tmp_path, interactive_only=False)
        assert len(found) == 1
        d = found[0]["path"]
        assert json.loads((d / "config.json").read_text())["context_window"] == 500_000

        assert cli.main(["--resume", d.name, "--model", SMALL, "-p", "second task"]) == 0
    finally:
        srv.close()
    resumed = srv.requests[3]
    assert resumed["model"] == SMALL
    # The note from the first run is still in the transcript; the newest one has the window in use now.
    windows = re.findall(r"/ ([\d,]+) tokens", json.dumps(resumed))
    assert windows[-1] == "272,000" and "500,000" in "".join(windows)


class _Terminal:
    def isatty(self):
        return True


def test_interactive_resume_with_model_takes_the_new_models_window(tmp_path, monkeypatch, two_windows):
    from freehand import ui

    monkeypatch.chdir(tmp_path)
    d = session.create(tmp_path, interactive=True, overrides={"model": BIG})
    seen = {}

    def run(self):
        seen["model"] = self.agent.cfg["model"]
        seen["window"] = self.agent.cfg["context_window"]
        return 0

    monkeypatch.setattr(ui.Interactive, "run", run)
    monkeypatch.setattr("sys.stdin", _Terminal())
    assert cli.main(["--resume", d.name, "--model", SMALL]) == 0
    assert seen == {"model": SMALL, "window": 272_000}
    assert json.loads((d / "config.json").read_text())["model"] == BIG   # for this run only, not saved as the default


def test_apply_run_overrides_repeating_same_model_preserves_saved_settings(two_windows, isolated_home):
    config = {
        "model": BIG, "provider": "openai-responses", "context_window": 500_000, "reasoning_effort": "high",
        "max_output_tokens": 8_000, "service_tier": "priority",
        "model_defaults": {"reasoning_effort": "medium"},
        "model_options": {
            BIG: {"reasoning_effort": "low", "context_window": 400_000, "max_output_tokens": 4_000,
                  "service_tier": "flex"},
            SMALL: {"reasoning_effort": "low", "max_output_tokens": 2_048},
        },
    }
    session.apply_run_overrides(config, {"model": BIG})
    assert config["model"] == BIG and config["reasoning_effort"] == "high"
    assert config["context_window"] == 500_000 and config["max_output_tokens"] == 8_000
    assert config["service_tier"] == "priority"

    # Explicit --effort still applies when repeating the saved model, without reapplying model_options defaults.
    session.apply_run_overrides(config, {"model": BIG, "reasoning_effort": "medium"})
    assert config["model"] == BIG and config["reasoning_effort"] == "medium"
    assert config["context_window"] == 500_000 and config["max_output_tokens"] == 8_000

    # Switching to a different model still applies its window and per-model options.
    session.apply_run_overrides(config, {"model": SMALL})
    assert config["model"] == SMALL and config["context_window"] == 272_000
    assert config["reasoning_effort"] == "low" and config["max_output_tokens"] == 2_048
    assert config["service_tier"] is None

    # Even when only another model is in model_options, repeating the saved model keeps its effort.
    other_only = {
        "model": BIG, "provider": "openai-responses", "context_window": 500_000, "reasoning_effort": "high",
        "model_defaults": {"reasoning_effort": "medium"},
        "model_options": {SMALL: {"reasoning_effort": "low"}},
    }
    session.apply_run_overrides(other_only, {"model": BIG})
    assert other_only["reasoning_effort"] == "high" and other_only["context_window"] == 500_000


def test_print_resume_repeating_same_model_preserves_explicit_effort(tmp_path, monkeypatch, capsys, two_windows):
    srv = FakeResponses([[say("1")], [say("2")], [say("3")], [say("4")], [say("5")]])
    try:
        session.save_setting("api_base", srv.url)
        session.save_setting("model_options", {
            BIG: {"reasoning_effort": "low"},
            SMALL: {"reasoning_effort": "low", "max_output_tokens": 2_048},
        })
        monkeypatch.chdir(tmp_path)
        assert cli.main(["--model", BIG, "--effort", "high", "-p", "start"]) == 0
        found = session.for_cwd(tmp_path, interactive_only=False)
        assert len(found) == 1
        d = found[0]["path"]

        assert cli.main(["--resume", d.name, "-p", "next"]) == 0
        assert cli.main(["--resume", d.name, "--model", BIG, "-p", "next"]) == 0
        assert cli.main(["--resume", d.name, "--model", BIG, "--effort", "high", "-p", "next"]) == 0
        assert cli.main(["--resume", d.name, "--model", SMALL, "-p", "next"]) == 0
    finally:
        srv.close()

    assert [req["model"] for req in srv.requests[:4]] == [BIG, BIG, BIG, BIG]
    assert [req["reasoning"]["effort"] for req in srv.requests[:4]] == ["high", "high", "high", "high"]
    assert srv.requests[4]["model"] == SMALL
    assert srv.requests[4]["reasoning"]["effort"] == "low"
    assert srv.requests[4]["max_output_tokens"] == 2_048
    saved = json.loads((d / "config.json").read_text())
    assert saved["model"] == BIG and saved["reasoning_effort"] == "high"


def test_interactive_resume_repeating_same_model_preserves_explicit_effort(tmp_path, monkeypatch, two_windows):
    from freehand import ui

    monkeypatch.chdir(tmp_path)
    session.save_setting("model_options", {
        BIG: {"reasoning_effort": "low"},
        SMALL: {"reasoning_effort": "low", "max_output_tokens": 2_048},
    })
    d = session.create(tmp_path, interactive=True, overrides={"model": BIG, "reasoning_effort": "high"})
    seen = []

    def run(self):
        seen.append({
            "model": self.agent.cfg["model"],
            "effort": self.agent.cfg["reasoning_effort"],
            "window": self.agent.cfg["context_window"],
            "max_output_tokens": self.agent.cfg.get("max_output_tokens"),
        })
        return 0

    monkeypatch.setattr(ui.Interactive, "run", run)
    monkeypatch.setattr("sys.stdin", _Terminal())
    assert cli.main(["--resume", d.name]) == 0
    assert cli.main(["--resume", d.name, "--model", BIG]) == 0
    assert cli.main(["--resume", d.name, "--model", BIG, "--effort", "medium"]) == 0
    assert cli.main(["--resume", d.name, "--model", SMALL]) == 0

    assert seen == [
        {"model": BIG, "effort": "high", "window": 500_000, "max_output_tokens": None},
        {"model": BIG, "effort": "high", "window": 500_000, "max_output_tokens": None},
        {"model": BIG, "effort": "medium", "window": 500_000, "max_output_tokens": None},
        {"model": SMALL, "effort": "low", "window": 272_000, "max_output_tokens": 2_048},
    ]
    saved = json.loads((d / "config.json").read_text())
    assert saved["model"] == BIG and saved["reasoning_effort"] == "high"
