"""Routing may save work, but it must never omit a test or turn an incomplete release green."""
import argparse
import ast
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace

import pytest

import conftest

ROOT = Path(__file__).resolve().parents[1]
ci = SimpleNamespace(**runpy.run_path(str(ROOT / '.github/scripts/ci.py')))
BASE = 'a' * 40


@pytest.mark.parametrize('path', [
    'SUPPORT.md', 'THIRD_PARTY_NOTICES.md', '.github/PULL_REQUEST_TEMPLATE.md',
    'README.md', 'README.zh-CN.md', 'CONTRIBUTING.md', 'CHANGELOG.md', 'LICENSE',
    'docs/releasing.md', 'docs/images/preview.png', 'docs/中文说明.md',
])
def test_documentation_allowlist(path):
    assert ci.documentation(path)


@pytest.mark.parametrize('path', [
    'src/freehand/ui.py', 'src/freehand/prompt.md', 'desktop/README.md', '.github/workflows/ci.yml',
    'tests/test_ci.py', 'pyproject.toml', 'uv.lock', 'AGENTS.md', 'docs/script.py', 'docs/site.js',
    'docs/package.json', 'README.py', 'new-file', '.github/ISSUE_TEMPLATE/build.py', '.github/CODEOWNERS',
    '.github/workflows/bug.yml', '.github/ISSUE_TEMPLATE/other.yml', '.github/PULL_REQUEST_TEMPLATE.py',
])
def test_unknown_and_executable_paths_require_full_checks(path):
    assert not ci.documentation(path)


def route(paths, event_name='push', ref='refs/heads/main', workflow='CI', base=BASE):
    event = {'before': base, 'pull_request': {'base': {'sha': base}}}
    return ci.full_checks(event_name, ref, workflow, event, lambda _: paths)


@pytest.mark.parametrize('event', ['push', 'pull_request'])
def test_docs_only_changes_skip_heavy_checks_but_mixed_changes_do_not(event):
    assert not route(['README.md', 'docs/releasing.md'], event_name=event)
    assert route(['README.md', 'src/freehand/ui.py'], event_name=event)
    assert route([], event_name=event)
    for template in ('bug', 'config', 'feature', 'question'):
        path = f'.github/ISSUE_TEMPLATE/{template}.yml'
        assert not route([path, 'SUPPORT.md'], event_name=event)
        assert route([path, '.github/workflows/ci.yml'], event_name=event)


@pytest.mark.parametrize('event,ref,workflow', [
    ('push', 'refs/tags/v1.0', 'Release'),
    ('push', 'refs/tags/v1.0', 'CI'),
    ('workflow_dispatch', 'refs/heads/main', 'Desktop release (explicit)'),
    ('workflow_dispatch', 'refs/heads/main', 'CI'),
    ('push', 'refs/heads/main', 'Another release caller'),
    ('workflow_call', 'refs/heads/main', 'CI'),
])
def test_release_and_unknown_callers_always_run_full_checks(event, ref, workflow):
    assert route(['README.md', '.github/ISSUE_TEMPLATE/bug.yml'], event, ref, workflow)


@pytest.mark.parametrize('base', [None, '', '0' * 40, '--output=somewhere', 'not-a-commit'])
def test_missing_or_untrusted_diff_bases_fall_back_to_full_checks(base):
    assert route(['README.md'], base=base)


def test_diff_errors_fall_back_to_full_checks():
    def unavailable(base):
        raise subprocess.CalledProcessError(128, ['git', 'diff'])
    assert ci.full_checks('push', 'refs/heads/main', 'CI', {'before': BASE}, unavailable)


def test_real_git_diff_includes_deleted_sources_when_renamed_into_docs(tmp_path, monkeypatch):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(tmp_path), *args], stderr=subprocess.DEVNULL).decode().strip()
    git('init')
    monkeypatch.setenv('GIT_AUTHOR_NAME', 'CI fixture')
    monkeypatch.setenv('GIT_COMMITTER_NAME', 'CI fixture')
    monkeypatch.setenv('GIT_AUTHOR_EMAIL', 'fixture@example.invalid')
    monkeypatch.setenv('GIT_COMMITTER_EMAIL', 'fixture@example.invalid')
    (tmp_path / 'source.py').write_text('pass\n')
    git('add', '.')
    git('commit', '-m', 'Initial source')
    base = git('rev-parse', 'HEAD')
    git('mv', 'source.py', 'README.md')
    git('commit', '-m', 'Move source into docs')
    monkeypatch.chdir(tmp_path)
    assert set(ci.changed_files(base)) == {'source.py', 'README.md'}
    assert ci.full_checks('push', 'refs/heads/main', 'CI', {'before': base}, ci.changed_files)


def results(full='true'):
    needs = {name: {'result': 'success'} for name in ci.CHECKS}
    needs['scope']['outputs'] = {'full': full}
    return needs


def test_complete_checks_pass_and_documented_skips_are_accepted():
    assert ci.failures(results()) == []
    needs = results('false')
    for name in ci.CHECKS:
        if name not in {'scope', 'quality'}:
            needs[name]['result'] = 'skipped'
    assert ci.failures(needs) == []


@pytest.mark.parametrize('name', ci.CHECKS)
@pytest.mark.parametrize('result', ['failure', 'cancelled', 'skipped', 'timed_out', 'unknown'])
def test_full_ci_fails_closed_for_every_incomplete_check(name, result):
    needs = results()
    needs[name]['result'] = result
    assert ci.failures(needs)


@pytest.mark.parametrize('name', ci.CHECKS)
def test_documentation_routing_cannot_hide_a_failed_job(name):
    needs = results('false')
    needs[name]['result'] = 'failure'
    assert ci.failures(needs)


@pytest.mark.parametrize('full', ['', None, 'maybe'])
def test_missing_scope_output_never_passes(full):
    assert ci.failures(results(full))


def test_result_gate_rejects_missing_or_unaccounted_checks():
    assert ci.failures({})
    needs = results()
    needs['unaccounted-job'] = {'result': 'failure'}
    assert ci.failures(needs)
    del needs['unaccounted-job'], needs['browser']
    assert ci.failures(needs)


def test_gate_and_workflow_account_for_the_same_jobs():
    import re
    source = (ROOT / '.github/workflows/ci.yml').read_text().split('jobs:', 1)[1]
    assert set(re.findall(r'^  ([\w-]+):$', source, re.MULTILINE)) == {*ci.CHECKS, 'result'}


@pytest.mark.parametrize('value', ['0/3', '4/3', '1/0', '-1/3', 'one/3', '1', '1/2/3', ''])
def test_invalid_shards_are_usage_errors(value):
    with pytest.raises(argparse.ArgumentTypeError, match='INDEX/COUNT'):
        conftest.shard(value)


def test_shard_numbers_are_one_based():
    assert conftest.shard('1/3') == (1, 3)
    assert conftest.shard('3/3') == (3, 3)


def test_core_and_browser_jobs_dump_thread_stacks_when_a_test_stalls():
    workflow = (ROOT / '.github/workflows/ci.yml').read_text()
    for job, next_job in [('core', 'browser'), ('browser', 'runtime-python39')]:
        section = workflow.split(f'\n  {job}:', 1)[1].split(f'\n  {next_job}:', 1)[0]
        assert '-o faulthandler_timeout=120' in section


def test_browser_factories_use_the_shared_binary_dependency():
    for path in (ROOT / 'tests').glob('test_*.py'):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in (node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)):
            factories = [node for node in ast.walk(function) if isinstance(node, ast.Call) and (
                isinstance(node.func, ast.Name) and node.func.id == 'CDPPage' or
                isinstance(node.func, ast.Attribute) and node.func.attr == 'CDPPage')]
            if factories:
                assert 'chrome_binary' in {arg.arg for arg in function.args.args}, (path.name, function.name)
                assert all(isinstance(call.args[0], ast.Name) and call.args[0].id == 'chrome_binary'
                           for call in factories), (path.name, function.name)


def test_aliased_and_nested_browser_fixtures_are_selected_without_starting_chrome(tmp_path):
    (tmp_path / 'conftest.py').write_text((ROOT / 'tests/conftest.py').read_text())
    (tmp_path / 'pytest.ini').write_text('[pytest]\nmarkers = browser: needs Chrome\n')
    (tmp_path / 'helpers.py').write_text(
        'import pytest\n'
        '@pytest.fixture\n'
        'def exported(chrome_binary):\n'
        '    raise AssertionError("Collection must not start Chrome")\n')
    (tmp_path / 'test_aliases.py').write_text(
        'import pytest\n'
        'from helpers import exported as renamed\n'
        '@pytest.fixture\n'
        'def nested(renamed): return renamed\n'
        '@pytest.fixture\n'
        'def page(): return "not a browser"\n'
        'def test_imported(renamed): pass\n'
        'def test_nested(nested): pass\n'
        'def test_core(page): pass\n'
        '@pytest.mark.browser\n'
        'def test_explicit(): pass\n')
    for suite, expected in [('browser', {'test_imported', 'test_nested', 'test_explicit'}),
                            ('core', {'test_core'})]:
        result = subprocess.run([sys.executable, '-m', 'pytest', '--collect-only', '-q', f'--suite={suite}'],
                                cwd=tmp_path, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stdout + result.stderr
        actual = {line.split('::')[1] for line in result.stdout.splitlines() if line.startswith('test_aliases.py::')}
        assert actual == expected


@pytest.mark.parametrize('binary', ['/fake/chrome', None])
def test_shared_binary_fixture_preserves_missing_browser_skips(monkeypatch, binary):
    import test_web_e2e
    monkeypatch.setattr(test_web_e2e, '_find_chrome', lambda: binary)
    if binary:
        assert conftest.chrome_binary.__wrapped__() == binary
    else:
        with pytest.raises(pytest.skip.Exception, match='Chrome/Chromium not installed'):
            conftest.chrome_binary.__wrapped__()


def test_real_collection_partitions_every_test_once_including_custom_browser_fixtures():
    def collect(*args):
        result = subprocess.run([sys.executable, '-m', 'pytest', '--collect-only', '-q', *args],
                                cwd=ROOT, env={**os.environ, 'PYTHONHASHSEED': 'random'},
                                capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr
        return {line for line in result.stdout.splitlines() if line.startswith('tests/') and '::' in line}
    all_tests = collect()
    core = collect('--suite=core')
    browser = collect('--suite=browser')
    assert core and browser and core.isdisjoint(browser)
    assert core | browser == all_tests
    assert any(node.startswith('tests/test_web_e2e_more.py::') for node in browser)
    assert any(node.startswith('tests/test_desktop_notice_page.py::') for node in browser)
    assert any(node.startswith('tests/test_web_timeline.py::') for node in browser)
    for module in ('test_web_math_ui', 'test_web_feel', 'test_web_attachments'):
        imported_fixture_tests = {node for node in all_tests if node.startswith(f'tests/{module}.py::')}
        assert imported_fixture_tests and imported_fixture_tests <= browser, module
    for count in (3, 4):
        shards = [collect('--suite=browser', f'--shard={index}/{count}') for index in range(1, count + 1)]
        assert all(shards) and set.union(*shards) == browser
        assert sum(map(len, shards)) == len(browser)
        assert shards[0] == collect('--suite=browser', f'--shard=1/{count}')
    core_shards = [collect('--suite=core', f'--shard={index}/3') for index in range(1, 4)]
    assert all(core_shards) and set.union(*core_shards) == core
    assert sum(map(len, core_shards)) == len(core)


def test_parallel_shard_runner_passes_all_shards_and_reports_failures(tmp_path):
    script = tmp_path / 'fake_pytest.py'
    script.write_text(
        'import pathlib, sys\n'
        'shard = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--shard="))\n'
        'junit = next(a.split("=", 1)[1] for a in sys.argv if a.startswith("--junitxml="))\n'
        'pathlib.Path(junit).write_text(shard)\n'
        'print(f"ran {shard}")\n'
        'if "--fail-on" in sys.argv and shard == sys.argv[sys.argv.index("--fail-on") + 1]:\n'
        '    raise SystemExit(1)\n'
    )
    junit_dir = tmp_path / 'results'
    junit_pattern = f'--junitxml={junit_dir}/core-shard-{{shard}}.xml'
    ok = subprocess.run(
        [sys.executable, str(ROOT / '.github/scripts/ci.py'), 'parallel', '--shards', '3',
         '--', sys.executable, str(script), junit_pattern],
        capture_output=True, text=True, timeout=15,
    )
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert {p.name: p.read_text() for p in junit_dir.glob('*.xml')} == {
        'core-shard-1.xml': '1/3', 'core-shard-2.xml': '2/3', 'core-shard-3.xml': '3/3',
    }
    fail = subprocess.run(
        [sys.executable, str(ROOT / '.github/scripts/ci.py'), 'parallel', '--shards', '3',
         '--', sys.executable, str(script), junit_pattern, '--fail-on', '2/3'],
        capture_output=True, text=True, timeout=15,
    )
    assert fail.returncode == 1
    assert 'Shard 1/3 (exit 0)' in fail.stdout and 'Shard 2/3 (exit 1)' in fail.stdout
    assert 'Shard 3/3 (exit 0)' in fail.stdout


UNSTABLE = (
    'import pathlib, pytest\n'
    '@pytest.mark.parametrize("n", range({count}))\n'
    'def test_unstable(n, request):\n'
    '    seen = pathlib.Path(f"seen-{{n}}-{{request.config.getoption(\'--shard\', \'\').replace(\'/\', \'of\')}}")\n'
    '    first = not seen.exists()\n'
    '    seen.touch()\n'
    '    assert {passes} and not first\n'
    'def test_steady(): pass\n'
)


def retry(folder, *arguments, shards=0):
    env = {**os.environ, 'GITHUB_STEP_SUMMARY': str(folder / 'summary.md')}
    env.pop('PYTEST_ADDOPTS', None)
    script = [sys.executable, str(ROOT / '.github/scripts/ci.py')]
    together = [*script, 'parallel', '--shards', str(shards), '--'] if shards else []
    return subprocess.run(
        [*together, *script, 'retry', '--', sys.executable, '-m', 'pytest', '-q', *arguments],
        cwd=folder, env=env, capture_output=True, text=True, timeout=120)


def test_a_few_failed_tests_run_once_more_and_a_pass_is_reported_not_hidden(tmp_path):
    (tmp_path / 'test_sample.py').write_text(UNSTABLE.format(count=ci.RETRY_LIMIT, passes=True))
    done = retry(tmp_path, '--junitxml=results/core.xml')
    assert done.returncode == 0, done.stdout + done.stderr
    first, second = (tmp_path / 'results/core.xml').read_text(), (tmp_path / 'results/core.rerun.xml').read_text()
    assert '<failure' in first and 'test_steady' in first      # the traceback of the first attempt is kept
    assert '<failure' not in second and 'test_steady' not in second and 'test_unstable[0]' in second
    names = [f'test_sample.py::test_unstable[{n}]' for n in range(ci.RETRY_LIMIT)]
    for name in names:
        assert f'::warning title=Unstable test::{name} failed, then passed when run once more' in done.stdout
    assert (tmp_path / 'summary.md').read_text().count('Unstable test') == len(names)


def test_a_test_that_fails_twice_fails_the_job(tmp_path):
    (tmp_path / 'test_sample.py').write_text(UNSTABLE.format(count=1, passes=False))
    done = retry(tmp_path)
    assert done.returncode == 1 and 'Failed again' in done.stdout
    assert '::warning' not in done.stdout and not (tmp_path / 'summary.md').exists()


def test_many_failures_are_a_real_break_and_are_not_run_again(tmp_path):
    (tmp_path / 'test_sample.py').write_text(UNSTABLE.format(count=ci.RETRY_LIMIT + 1, passes=True))
    done = retry(tmp_path, '--junitxml=results/core.xml')
    assert done.returncode == 1 and f'more than {ci.RETRY_LIMIT} are not run again' in done.stdout
    assert not (tmp_path / 'results/core.rerun.xml').exists() and '::warning' not in done.stdout


def test_only_failed_tests_are_run_again_not_usage_errors_or_passing_runs(tmp_path):
    (tmp_path / 'test_sample.py').write_text('def test_steady(): pass\n')
    assert retry(tmp_path, '--no-such-option').returncode == 4
    passed = retry(tmp_path)
    assert passed.returncode == 0 and 'once more' not in passed.stdout
    assert ci.failed_tests(tmp_path / 'missing') == []


def test_shards_running_together_each_repeat_their_own_failed_test(tmp_path):
    (tmp_path / 'conftest.py').write_text('def pytest_addoption(parser): parser.addoption("--shard")\n')
    (tmp_path / 'test_sample.py').write_text(UNSTABLE.format(count=1, passes=True))
    done = retry(tmp_path, '--junitxml=results/core-{shard}.xml', shards=3)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.count('::warning title=Unstable test::test_sample.py::test_unstable[0]') == 3
    assert sorted(p.name for p in (tmp_path / 'results').iterdir()) == sorted(
        f'core-{n}{suffix}.xml' for n in (1, 2, 3) for suffix in ('', '.rerun'))


def test_core_and_browser_suites_repeat_failed_tests_but_the_browser_health_check_does_not():
    workflow = (ROOT / '.github/workflows/ci.yml').read_text()
    core = workflow.split('\n  core:', 1)[1].split('\n  browser:', 1)[0]
    browser = workflow.split('\n  browser:', 1)[1].split('\n  runtime-python39:', 1)[0]
    assert ('ci.py parallel --shards 3 --\n          uv run --no-sync python .github/scripts/ci.py retry --\n'
            '          uv run --no-sync pytest -q --suite=core') in core
    assert browser.count('ci.py retry --\n          uv run --no-sync pytest -q --suite=browser --require-browser') == 2
    health = next(line for line in browser.splitlines() if 'browser_connects' in line)
    assert 'retry' not in health and core.count('retry') == 1 and browser.count('retry') == 2


def test_core_job_uses_in_runner_parallel_shards():
    workflow = (ROOT / '.github/workflows/ci.yml').read_text()
    section = workflow.split('\n  core:', 1)[1].split('\n  browser:', 1)[0]
    assert 'ci.py parallel --shards 3 --' in section


@pytest.mark.parametrize('failed', [False, True])
def test_result_entrypoint_sets_exit_status_and_writes_the_job_summary(tmp_path, monkeypatch, failed):
    needs = results()
    if failed:
        needs['browser']['result'] = 'failure'
    summary = tmp_path / 'summary.md'
    monkeypatch.setenv('CI_NEEDS', json.dumps(needs))
    monkeypatch.setenv('GITHUB_STEP_SUMMARY', str(summary))
    result = subprocess.run([sys.executable, str(ROOT / '.github/scripts/ci.py'), 'result'],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == int(failed), result.stderr
    assert '| browser | ' + ('failure' if failed else 'success') + ' |' in summary.read_text()
    assert 'All required checks passed.' in result.stdout if not failed else 'browser: failure' in result.stdout


def chrome_bundle(tmp_path, name='arm64'):
    bundle = tmp_path / name
    binary = bundle / 'Contents/MacOS/Google Chrome for Testing'
    binary.parent.mkdir(parents=True)
    binary.write_text('fake executable')
    binary.chmod(0o755)
    resources = bundle / 'Contents/Resources'
    resources.mkdir()
    (resources / 'version').write_text('test version')
    (resources / 'current').symlink_to('version')
    return binary


def test_prepare_chrome_restores_app_bundle_and_preserves_resources_and_source(tmp_path):
    binary = chrome_bundle(tmp_path)
    prepared = ci.prepare_chrome(binary, 'macOS', tmp_path / 'runner')
    assert prepared.parents[2].name == 'Chrome for Testing.app'
    assert prepared.read_text() == binary.read_text() == 'fake executable'
    assert os.access(prepared, os.X_OK)
    resource = prepared.parents[1] / 'Resources/current'
    assert resource.is_symlink() and resource.read_text() == 'test version'


@pytest.mark.parametrize('platform,bundle', [('Linux', 'chrome-linux'), ('macOS', 'Chrome.app')])
def test_prepare_chrome_leaves_native_paths_unchanged(tmp_path, platform, bundle):
    binary = chrome_bundle(tmp_path, bundle)
    temporary = tmp_path / 'runner'
    assert ci.prepare_chrome(binary, platform, temporary) == binary
    assert not temporary.exists()


def test_prepare_chrome_rejects_missing_or_malformed_macos_bundles(tmp_path):
    with pytest.raises(FileNotFoundError):
        ci.prepare_chrome(tmp_path / 'missing', 'macOS', tmp_path / 'runner')
    executable = tmp_path / 'chrome'
    executable.touch()
    with pytest.raises(ValueError, match='Contents/MacOS'):
        ci.prepare_chrome(executable, 'macOS', tmp_path / 'runner')


def test_chrome_entrypoint_exports_prepared_path_before_browser_health_check(tmp_path, monkeypatch):
    binary = chrome_bundle(tmp_path)
    output = tmp_path / 'env'
    monkeypatch.setenv('CHROME_BINARY', str(binary))
    monkeypatch.setenv('RUNNER_OS', 'macOS')
    monkeypatch.setenv('RUNNER_TEMP', str(tmp_path / 'runner'))
    monkeypatch.setenv('GITHUB_ENV', str(output))
    result = subprocess.run([sys.executable, str(ROOT / '.github/scripts/ci.py'), 'chrome'],
                            capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stderr
    prepared = tmp_path / 'runner/Chrome for Testing.app/Contents/MacOS/Google Chrome for Testing'
    assert output.read_text() == f'FREEHAND_CHROME={prepared}\n'
    workflow = (ROOT / '.github/workflows/ci.yml').read_text()
    assert workflow.index('ci.py chrome') < workflow.index('-k browser_connects') < workflow.index('--suite=browser')
    assert 'FREEHAND_CHROME: ${{ steps.chrome.outputs.chrome-path }}' not in workflow


@pytest.mark.parametrize('location', ['ProgramFiles', 'ProgramFiles(x86)', None])
def test_windows_ci_requires_preinstalled_chrome_before_browser_checks(tmp_path, monkeypatch, location):
    for root in ('ProgramFiles', 'ProgramFiles(x86)'):
        directory = tmp_path / f'Fake {root}'
        monkeypatch.setenv(root, str(directory))
        if root == location:
            chrome = directory / 'Google/Chrome/Application/chrome.exe'
            chrome.parent.mkdir(parents=True)
            chrome.touch()
    # A downloaded test build must not mask a missing browser on the Windows runner.
    downloaded = tmp_path / 'chrome.exe'
    downloaded.touch()
    if location is None:
        with pytest.raises(FileNotFoundError, match='Google Chrome'):
            ci.prepare_chrome(downloaded, 'Windows', tmp_path)
    else:
        assert ci.prepare_chrome(downloaded, 'Windows', tmp_path) == chrome.resolve()


def test_only_non_windows_browser_jobs_download_chrome_for_testing():
    workflow = (ROOT / '.github/workflows/ci.yml').read_text()
    browser = workflow.split('\n  browser:', 1)[1].split('\n  runtime-python39:', 1)[0]
    setup = browser.split('uses: browser-actions/setup-chrome@', 1)[1].split('      - ', 1)[0]
    assert "if: runner.os != 'Windows'" in setup
    assert 'chrome-version: stable' in setup


def test_windows_chrome_entrypoint_does_not_need_a_download(tmp_path, monkeypatch):
    chrome = tmp_path / 'Program Files/Google/Chrome/Application/chrome.exe'
    chrome.parent.mkdir(parents=True)
    chrome.touch()
    output = tmp_path / 'env'
    monkeypatch.setenv('ProgramFiles', str(tmp_path / 'Program Files'))
    monkeypatch.delenv('CHROME_BINARY', raising=False)
    monkeypatch.setenv('RUNNER_OS', 'Windows')
    monkeypatch.setenv('RUNNER_TEMP', str(tmp_path))
    monkeypatch.setenv('GITHUB_ENV', str(output))
    # Windows can restore the real ProgramFiles when starting a child process.
    monkeypatch.setattr(sys, 'argv', ['ci.py', 'chrome'])
    assert ci.main() == 0
    assert output.read_text() == f'FREEHAND_CHROME={chrome.resolve()}\n'
