# CI: fast feedback, complete checks

The normal entry point is [CI](../.github/workflows/ci.yml). It runs for every PR and every push to `main`.
The release workflows reuse it **on the release commit**, not on an unrelated green revision of `main`.

```text
change scope ──┐
quick checks ──┴─► core + browser + runtime/install/dependencies ──► CI result
```

## What runs

| Check | Coverage |
| --- | --- |
| Quick checks | Python/JS/workflow syntax, CI contracts, documentation assets, wheel and sdist builds; runs once |
| Core | Non-browser tests (backend + Node contracts): Linux/macOS/Windows × Python 3.10/3.14, 3 shards each |
| Browser | Chrome-required journeys and UI interactions: Linux × 3, macOS × 4, Windows essentials (3.10) |
| Runtime / install / dependencies | Python 3.9 imports, Linux/Windows CLI installs, desktop dependency audit |
| CI result | Always runs; verifies that every applicable job succeeded and writes a readable summary |

Core and browser are disjoint test sets. The default `pytest -q` still runs their union. CI does not turn errors
into warnings or accept a missing browser. JUnit results and the 20 slowest test
phases are recorded; a test stalled for two minutes dumps thread stacks. Browser failures retain screenshots and bounded
diagnostic state when the renderer responds. A DevTools timeout reports the method and browser process status
instead of waiting for another command on the same connection. Artifact names include the platform and shard
so that results cannot overwrite one another.

The quick path covers allowlisted root documentation, documentation under `docs/`, the PR template and the
four named issue forms/config files in `.github/ISSUE_TEMPLATE/`. A source change mixed with
docs, an unknown file type, a missing diff base, or any release caller takes the full path. Renaming a source file
into documentation is still a source change. We do **not** skip the workflow with `paths-ignore`: every PR gets a
final check, including docs-only PRs.

Superseded PR runs and ordinary `main` runs are cancelled. Release callers have separate concurrency groups and are
not cancelled by ordinary CI runs. Desktop packaging relies on the shared source checks instead of running the full
suite again on all three packaging runners; native dependency and built-binary smoke checks remain in place.

## One repeat for a few failed tests

Many tests here use real processes, sockets and timers, and a loaded runner sometimes makes one of them miss its
deadline. With fourteen test jobs in a run, one such test used to turn the whole run red: from 23 to 25 December
2026 only 17 of 40 PR runs passed on the first attempt, and the failures were spread over 53 different tests.

When a core or browser test command ends with **one to three** failed tests, `ci.py retry` runs only those tests once
more in the same job. If they all pass, the job passes and each is reported as an **Unstable test** warning on the
run's page and in the job summary. The first attempt's traceback stays in the JUnit file; the second attempt is
written next to it as `*.rerun.xml`.

This is not a way to ignore a failure:

- A test that fails twice fails the job. So do more than three failures in one command, without a second attempt.
- A crash, a stalled run, a usage error and the browser startup check are never repeated.
- A warning is a defect to fix, in the test or in the product: a race that a second attempt hides is still a race.
  Look at the warnings of recent runs before a release and fix the tests that keep appearing.

## Required-check migration

Configure branch protection/rulesets to require **`CI result`**, rather than individual matrix job names. Do this
when adopting the workflow: the former `test (...)` and `ui` job names no longer exist, and platform jobs are
intentionally skipped for documentation or template-only PRs. Workflow files cannot change the repository's ruleset
for you.

The result gate only accepts skipped platform jobs after a successful quick-path classification. A failure,
cancellation, missing scope output or missing job result cannot pass the gate. Releases never use the docs exception.

## Reproduce locally

```sh
uv sync --locked --extra dev
uv run pyflakes src tests .github/scripts
uv run pytest -q                                  # everything, as before
uv run pytest -q --suite=core --durations=20       # no Chrome needed
uv run pytest -q --suite=browser --require-browser --shard=2/3 --durations=20  # Linux
uv run pytest -q --suite=browser --require-browser --shard=2/4 --durations=20  # macOS
uv run pytest -q tests/test_ci.py tests/test_release_workflows.py
```

All test functions and fixtures constructing a `CDPPage` request the shared `chrome_binary` fixture. Tests depending
on it are classified as browser tests automatically, including imported, renamed and nested page fixtures. A regression
test enforces this dependency so reusing a fixture cannot silently send browser work to a job without Chrome or fonts.
An explicit `browser` marker is also supported. Sharding hashes the full pytest node ID with SHA-256, not Python's
randomized `hash()`. Collection tests verify that the two suites cover every test exactly once, imported browser
fixtures stay in the browser suite, and shards cover that suite without overlap. Run the same shard number/count to
reproduce a CI failure; no parallel-test plugin is needed.

## Reading a red check

Browser jobs first restore Chrome's `.app` bundle on macOS and check that its renderer responds. An invalid browser
installation fails immediately at that step, rather than timing out once per test. Startup failures also close the
browser and its temporary profile. `--version` alone is not enough: Chrome can print its version while unable to render.

Start with the **CI result** job summary, then open the failed job's test output and artifacts. Do not infer the cause
from a red badge alone:

- A test assertion needs investigation; a passing rerun is evidence of instability, not proof of a fix. The same
  holds for an **Unstable test** warning on a green run.
- Browser startup or communication errors need the failure diagnostics and runner timings. Do not solve them by
  disabling assertions or endlessly increasing waits.
- A failed npm audit is a dependency issue. Do not omit build dependencies or run `npm audit fix --force` blindly.
  Accept an advisory in `.github/scripts/npm_audit.py` only after confirming that the installed code is unaffected
  (see `docs/releasing.md`).
- A green shared CI followed by a red publishing job is a **release** failure. PyPI `invalid-publisher` requires the
  maintainer to configure the matching trusted publisher/environment in PyPI. Linux deb packaging requires valid
  package homepage and maintainer metadata. Neither is fixed by rerunning the test suite.

Compare actual job and queue timings after rollout before promising a wall-clock target. The workflow reduces
repeated work and splits browser tests; runner availability and the slowest shard still determine elapsed time.
