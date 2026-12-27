"""Run npm audit for desktop/ and fail on every moderate or worse advisory except reviewed exceptions.

npm has no way to accept a single advisory, so `npm audit --audit-level=moderate` turns one over-broad advisory
range into a red CI for every pull request. Each exception names the exact installed versions that were reviewed,
and expires so that it is looked at again. Standard library only.
"""
import datetime
import json
from pathlib import Path
import shutil
import subprocess
import sys

LEVELS = {'info': 0, 'low': 1, 'moderate': 2, 'high': 3, 'critical': 4}

ACCEPTED = {
    # The flaw is in glob 9+'s Ignore class (src/ignore.ts, `slashRoot`). glob 7 matches `ignore` patterns with
    # minimatch against relative paths and has no such code, but the advisory range is "<= 14.0.5" and no 7.x fix
    # exists. glob 7.2.3 reaches us only through electron-builder 26 (@electron/asar 3, rimraf 2), whose callback
    # API rules out overriding it with glob 14.
    'GHSA-c6wh-w8c3-cv3g': {'package': 'glob', 'versions': {'7.2.3'}, 'expires': '2027-02-28'},
}


def advisories(report):
    """Yield (id, package, severity) for each advisory, skipping entries that only depend on a vulnerable package."""
    for name, entry in (report.get('vulnerabilities') or {}).items():
        for via in entry.get('via') or []:
            if isinstance(via, dict):
                ident = str(via.get('url', '')).rstrip('/').rsplit('/', 1)[-1] or str(via.get('source', ''))
                yield ident, via.get('name') or name, via.get('severity') or entry.get('severity')


def installed(lock, package):
    found = set()
    for path, meta in (lock.get('packages') or {}).items():
        if path.rsplit('node_modules/', 1)[-1] == package and path:
            found.add(meta.get('version'))
    return found


def problems(report, lock, today, level='moderate'):
    if not isinstance(report, dict) or 'error' in report or 'vulnerabilities' not in report:
        return ['npm audit did not return a report: %s' % json.dumps(report)[:500]]
    out = []
    for ident, package, severity in sorted(set(advisories(report))):
        if LEVELS.get(severity, 4) < LEVELS[level]:
            continue
        rule = ACCEPTED.get(ident)
        if rule is None or rule['package'] != package:
            out.append('%s (%s, %s) is not an accepted exception' % (ident, package, severity))
            continue
        if today > datetime.date.fromisoformat(rule['expires']):
            out.append('%s (%s): the exception expired on %s; review it again' % (ident, package, rule['expires']))
            continue
        extra = installed(lock, package) - rule['versions']
        if extra:
            out.append('%s (%s): installed %s was not reviewed for this exception' % (
                ident, package, ', '.join(sorted(map(str, extra)))))
    return out


def main(cwd='.'):
    # npm is npm.cmd on Windows, which is found only by its full name
    run = subprocess.run([shutil.which('npm') or 'npm', 'audit', '--json'], cwd=cwd, capture_output=True, text=True,
                         encoding='utf-8')
    try:
        report = json.loads(run.stdout)
    except ValueError:
        report = {'error': run.stderr.strip() or run.stdout.strip()}
    lock = json.loads((Path(cwd) / 'package-lock.json').read_text(encoding='utf-8'))
    found = problems(report, lock, datetime.date.today())
    for line in found:
        print('npm audit: ' + line, file=sys.stderr)
    if not found:
        accepted = sorted({i for i, _, _ in advisories(report)})
        print('npm audit: no unreviewed advisories' + (' (accepted: %s)' % ', '.join(accepted) if accepted else ''))
    return 1 if found else 0


if __name__ == '__main__':
    sys.exit(main())
