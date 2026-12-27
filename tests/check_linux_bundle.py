"""The desktop CLI can exit successfully even if its Bash tool failed to start (#599)."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from fakes import FakeResponses, call, say


def check(binary: Path) -> None:
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        home = work / "config"
        home.mkdir()
        server = FakeResponses([[call("bash", 1, command="echo ok > marker", timeout_s=10,
                                      description="Write a test marker")], [say("Done")]])
        try:
            settings = {"auth": "none", "api_base": server.url, "provider": "openai-responses"}
            (home / "config.json").write_text(json.dumps(settings))
            env = {"PATH": os.defpath, "HOME": folder, "FREEHAND_HOME": str(home)}
            subprocess.run([binary, "-p", "Write a test marker"], env=env, cwd=work, check=True, timeout=60)
            if not (work / "marker").is_file() or (work / "marker").read_text().strip() != "ok":
                raise SystemExit("The bundled CLI could not run system Bash")
        finally:
            server.close()


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve())
