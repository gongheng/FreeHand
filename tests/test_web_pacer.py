"""Exercise the shipped pacing of streamed text on a clock of its own, without a browser."""
from pathlib import Path
import shutil
import subprocess

import pytest

from freehand import server


@pytest.mark.parametrize("case", ["quick_draws", "slow_draws", "slow_draws_end"])
def test_streamed_text_is_drawn_at_a_pace_the_machine_keeps_up_with(case):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    result = subprocess.run(
        [node, str(Path(__file__).with_name("web_pacer.js")), case,
         str(Path(server.__file__).parent / "web" / "app.js")],
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "ok\n"
