# Running benchmarks

Use the [headless runtime](../src/freehand/runtime/) inside each task environment. If your benchmark uses Harbor,
[the adapter](#using-harbor) sets up the session and collects the results for you. Otherwise, your runner can start
Freehand directly. Either way, the evaluation framework supplies the task, enforces resource and time limits, and
scores the result. Freehand runs the agent loop.

For everyday scripts, [`freehand -p`](usage.md) runs without an interactive interface but still reads local settings.
It can also include project instructions and skills. For controlled evaluations, start a fresh session per trial in an
isolated environment without your personal configuration. See [Security](security.md) before running untrusted tasks.

## Using other evaluation frameworks

The default Responses API path needs Bash and Python 3.9+ with only the standard library. You do not need Harbor or
the Freehand CLI. Use the same Freehand revision for the runtime and prompt:

| Session path | Contents |
| --- | --- |
| `src/` | The contents of [`src/freehand/runtime/`](../src/freehand/runtime/), including `run.sh` |
| `prompt.md` | The [base system prompt](../src/freehand/prompt.md) |
| `task.md` | The first user message, supplied by your runner |
| `config.json` | The model, endpoint, working directory and other runtime settings for this trial |

### Run a sample task

Run this from the Freehand repository root **inside an isolated task environment**. Set `API_BASE` to the URL of a
Responses-compatible proxy reachable from that environment, including `/v1`. The example assumes the proxy handles
authentication. Keep credentials out of the session files and logs.

```bash
session=$(mktemp -d)
export FREEHAND_SESSION="$session" FREEHAND_HOME="$session/home"
cp -R src/freehand/runtime "$session/src"
cp src/freehand/prompt.md "$session/prompt.md"
mkdir "$session/work"
printf '%s\n' 'Create hello.txt containing hello in the working directory.' > "$session/task.md"

python3 - "${API_BASE:?Set API_BASE to the proxy URL including /v1}" <<'PY'
import json, os, sys
from pathlib import Path

session = Path(os.environ["FREEHAND_SESSION"])
config = {
    "workdir": str(session / "work"),
    "model": "gpt-6-astra",
    "reasoning_effort": "high",
    "api_base": sys.argv[1],
    "auth": "api_key",
    "stream": False,
    "prompt_cache_key": False,
}
(session / "config.json").write_text(json.dumps(config))
PY

bash "$session/src/run.sh" && cat "$session/log/result.md"
```

### Configure and collect each trial

For a real task, point `workdir` at the prepared workspace and replace `task.md` with the task instructions.
`FREEHAND_SESSION` selects the session directory, not the workspace. Reusing the directory resumes the previous
session instead of starting a new task. Record the Freehand revision, model, reasoning effort and runtime settings
alongside each result. To compare runners, match the task text (including any environment notes) and settings.

- Check `$session/work/hello.txt` in the sample or run your evaluator against the task workspace. A successful process
  exit does not mean the task passed.
- Read `log/result.md` for the final reply and `.state/meta.json` for `status`, `input_tokens`, `cached_tokens`,
  `output_tokens` and `cost_usd`. Treat the cost as unknown if `cost_known` is false.
- Collect `transcript.json` and `log/` if you need to inspect a run. Keep these private: they can contain task data
  and command output.

## Using Harbor

The built-in adapter is `freehand.integrations.harbor:FreehandAgent`. It copies the runtime and prompt into the task
container, writes `task.md` and `config.json`, and starts the same `src/run.sh` as above. It reports token counts
and cost to Harbor and downloads the session to the `harness/` subdirectory of the trial's agent logs.

Harbor is not a dependency of Freehand. Install it alongside Freehand on the host running the benchmark (Python 3.12+).
Set `TASK_DIR` to the Harbor task directory and `API_BASE` to the proxy URL as above. If the proxy handles
authentication, leave `OPENAI_API_KEY` unset inside the task container.

```bash
pip install git+https://github.com/microsoft/FreeHand harbor
harbor run -p "$TASK_DIR" -a freehand.integrations.harbor:FreehandAgent -m gpt-6-astra \
  --ak reasoning_effort=high --ak api_base="$API_BASE"
```

The adapter fixes a few settings so that runs are comparable with each other:

- one JSON response per request (no streaming) and no `prompt_cache_key`;
- the API key from the environment (`auth=api_key`), never a ChatGPT sign-in.

A benchmark session has no context window recorded, so the status line shows the context size without `/ <window>`.

## Cost estimates

Harbor reports the same cost estimate the runtime uses for the model's status line. Freehand applies the selected
model's rates to the token counts reported by the API, including cache reads, cache writes and long-context pricing
where applicable. It uses its built-in prices first, then `models.json` if available inside the task container.
The adapter does not copy your local price catalog into the container.

If no prices are available, Freehand uses the cost reported by the API when provided. Otherwise the session cost is
unknown (`null` in Harbor), not zero.

To reproduce the previous flat rates ($10 / $1 / $50 per million input / cached input / output tokens), add this
option to `harbor run`. Prices are in USD **per token** and override the model's rates for the entire run.
Omitting `cache_write` prices cache writes as ordinary input.

```bash
--ak 'pricing_per_token={"input":0.00001,"cached_input":0.000001,"output":0.00005}'
```
