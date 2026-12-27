"""Conservative change routing, parallel shard execution, one repeat of a few failed tests, and the single required
CI result. Standard library only."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile


CHECKS = ('scope', 'quality', 'core', 'browser', 'runtime-python39', 'install-script', 'desktop-dependencies')
# Of the 71 test jobs that failed from 23 to 25 December 2026, 62 had one failed test and none had more than three.
# More failures than that in one run are treated as a real break and are not repeated.
RETRY_LIMIT = 3


def documentation(path):
    p = PurePosixPath(path)
    if len(p.parts) == 1:
        return p.name in {
            'LICENSE', 'CHANGELOG.md', 'CONTRIBUTING.md', 'CODE_OF_CONDUCT.md', 'SECURITY.md',
            'SUPPORT.md', 'THIRD_PARTY_NOTICES.md',
        } or (p.name.startswith('README') and p.suffix == '.md')
    # Only contributor-facing forms, never workflows or arbitrary GitHub configuration.
    if p == PurePosixPath('.github/PULL_REQUEST_TEMPLATE.md'):
        return True
    if p.parent == PurePosixPath('.github/ISSUE_TEMPLATE'):
        return p.name in {'bug.yml', 'config.yml', 'feature.yml', 'question.yml'}
    return p.parts[0] == 'docs' and p.suffix.lower() in {'.md', '.png', '.jpg', '.jpeg', '.svg', '.webp', '.gif'}


def full_checks(event_name, ref, workflow, event, changed):
    # Reusable release checks must validate the release ref even when its last change was documentation.
    if workflow != 'CI' or event_name not in {'push', 'pull_request'}:
        return True
    if event_name == 'push' and ref != 'refs/heads/main':
        return True
    if event_name == 'pull_request':
        base = event.get('pull_request', {}).get('base', {}).get('sha')
    else:
        base = event.get('before')
    if not isinstance(base, str) or not re.fullmatch(r'[0-9a-f]{40}', base) or base == '0' * 40:
        return True
    try:
        paths = changed(base)
    except (OSError, subprocess.CalledProcessError):
        return True
    return not paths or not all(documentation(path) for path in paths)


def failures(needs):
    errors = []
    if set(needs) != set(CHECKS):
        errors.append('Missing or unexpected check results')
    scope = needs.get('scope', {})
    full = scope.get('outputs', {}).get('full')
    if full not in {'true', 'false'}:
        errors.append('Change scope was not determined')
    for name in CHECKS:
        result = needs.get(name, {}).get('result', 'missing')
        allowed = {'success', 'skipped'} if full == 'false' and name not in {'scope', 'quality'} else {'success'}
        if result not in allowed:
            errors.append(f'{name}: {result}')
    return errors


def changed_files(base):
    # No rename detection: moving source code into docs is still a source-code deletion, not a docs-only change.
    output = subprocess.check_output(
        ['git', 'diff', '--name-only', '--no-renames', '-z', base, 'HEAD', '--'], stderr=subprocess.DEVNULL)
    return [os.fsdecode(path) for path in output.split(b'\0') if path]


def prepare_chrome(binary, platform, temporary):
    if platform == 'Windows':
        # Chrome for Testing intermittently cancels the first loopback navigation on Windows runners.
        for root in ('ProgramFiles', 'ProgramFiles(x86)'):
            if directory := os.environ.get(root):
                chrome = Path(directory) / 'Google/Chrome/Application/chrome.exe'
                if chrome.is_file():
                    return chrome.resolve(strict=True)
        raise FileNotFoundError('System Google Chrome not found in Windows Program Files')
    binary = Path(binary).resolve(strict=True)
    if platform != 'macOS':
        return binary
    if binary.parent.name != 'MacOS' or binary.parent.parent.name != 'Contents':
        raise ValueError('Chrome must be inside Contents/MacOS on macOS')
    bundle = binary.parents[2]
    if bundle.suffix == '.app':
        return binary
    # setup-chrome flattens the bundle; Chrome's renderer requires a real .app parent on macOS.
    target = Path(temporary) / 'Chrome for Testing.app'
    shutil.copytree(bundle, target, symlinks=True)
    return target / binary.relative_to(bundle)


def run_parallel(shards, command):
    if shards < 1 or not command:
        raise ValueError('parallel requires shards >= 1 and a command')

    def run_one(index):
        cmd = [arg.replace('{shard}', str(index)) for arg in command]
        for arg in cmd:
            if arg.startswith('--junitxml='):
                Path(arg.split('=', 1)[1]).parent.mkdir(parents=True, exist_ok=True)
        cmd.append(f'--shard={index}/{shards}')
        proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors='replace')
        return index, proc.returncode, proc.stdout

    with ThreadPoolExecutor(max_workers=shards) as pool:
        results = sorted(pool.map(run_one, range(1, shards + 1)), key=lambda item: item[0])
    failed = False
    for index, code, output in results:
        print(f'=== Shard {index}/{shards} (exit {code}) ===')
        if output:
            print(output, end='' if output.endswith('\n') else '\n')
        failed = failed or code != 0
    return int(failed)


def failed_tests(cache):
    try:
        recorded = json.loads((Path(cache) / 'v/cache/lastfailed').read_text())
    except (OSError, ValueError):
        return []
    return sorted(recorded) if isinstance(recorded, dict) else []


def run_with_retry(command, limit=RETRY_LIMIT):
    """Run a pytest command; when at most `limit` tests fail, run only those once more. Both attempts are reported."""
    if not command:
        raise ValueError('retry requires a pytest command')
    # A folder of its own: shards running at the same time would overwrite each other's record of failed tests.
    cache = tempfile.mkdtemp(prefix='ci-retry-')
    try:
        first = subprocess.run([*command, '-o', f'cache_dir={cache}']).returncode
        failed = failed_tests(cache)
        # pytest exits with 1 only when tests failed; a crash, an interruption or a usage error is not repeated.
        if first != 1 or not failed or len(failed) > limit:
            if first == 1 and len(failed) > limit:
                print(f'{len(failed)} tests failed; more than {limit} are not run again.', flush=True)
            return first
        print(f'=== Running {len(failed)} failed test(s) once more: {", ".join(failed)} ===', flush=True)
        # The first report keeps the failure's traceback, so the second one gets its own file.
        again = [re.sub(r'^(--junitxml=.*?)(\.xml)?$', r'\1.rerun\2', arg) if arg.startswith('--junitxml=') else arg
                 for arg in command]
        second = subprocess.run(
            [*again, '-o', f'cache_dir={cache}', '--last-failed', '--last-failed-no-failures', 'none']).returncode
        if second != 0:
            print('=== Failed again: this is not treated as an unstable test ===', flush=True)
            return 1
        for name in failed:
            # GitHub shows these on the run's page, so a test that needs a second attempt is never silent.
            print(f'::warning title=Unstable test::{name} failed, then passed when run once more', flush=True)
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as output:
                output.write(''.join(f'- Unstable test: `{name}` failed, then passed when run once more\n'
                                     for name in failed))
        return 0
    finally:
        shutil.rmtree(cache, ignore_errors=True)


def parse_parallel_args(argv):
    if '--' not in argv:
        raise SystemExit('Usage: ci.py parallel --shards N -- <command...>')
    split = argv.index('--')
    flags, command = argv[:split], argv[split + 1:]
    if len(flags) != 2 or flags[0] != '--shards':
        raise SystemExit('Usage: ci.py parallel --shards N -- <command...>')
    shards = int(flags[1])
    if shards < 1 or not command:
        raise SystemExit('Usage: ci.py parallel --shards N -- <command...>')
    return shards, command


def main():
    if sys.argv[1:2] == ['parallel']:
        shards, command = parse_parallel_args(sys.argv[2:])
        return run_parallel(shards, command)
    if sys.argv[1:3] == ['retry', '--'] and len(sys.argv) > 3:
        return run_with_retry(sys.argv[3:])
    if sys.argv[1:] == ['chrome']:
        binary = prepare_chrome(os.environ.get('CHROME_BINARY'), os.environ['RUNNER_OS'], os.environ['RUNNER_TEMP'])
        with open(os.environ['GITHUB_ENV'], 'a') as output:
            output.write(f'FREEHAND_CHROME={binary}\n')
        print(f'Test browser: {binary}')
        return 0
    if sys.argv[1:] == ['scope']:
        event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text())
        full = full_checks(os.environ['GITHUB_EVENT_NAME'], os.environ['GITHUB_REF'], os.environ['GITHUB_WORKFLOW'],
                           event, changed_files)
        with open(os.environ['GITHUB_OUTPUT'], 'a') as output:
            output.write(f'full={str(full).lower()}\n')
        print('Full checks required' if full else 'Docs or templates only: quick checks are sufficient')
        return 0
    if sys.argv[1:] == ['result']:
        needs = json.loads(os.environ['CI_NEEDS'])
        errors = failures(needs)
        rows = ['## CI result', '', '| Check | Result |', '| --- | --- |']
        rows += [f"| {name} | {needs.get(name, {}).get('result', 'missing')} |" for name in CHECKS]
        if needs.get('scope', {}).get('outputs', {}).get('full') == 'false':
            rows += ['', 'Documentation-only change: platform and browser jobs are intentionally skipped.']
        rows += ['', *(errors or ['All required checks passed.'])]
        summary = '\n'.join(rows) + '\n'
        print(summary)
        if os.environ.get('GITHUB_STEP_SUMMARY'):
            with open(os.environ['GITHUB_STEP_SUMMARY'], 'a') as output:
                output.write(summary)
        return int(bool(errors))
    raise SystemExit('Usage: ci.py scope|result|chrome|parallel|retry')


if __name__ == '__main__':
    sys.exit(main())
