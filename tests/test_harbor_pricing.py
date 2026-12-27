"""Exercise the Harbor adapter with the real runtime but no Harbor installation or API calls."""
import asyncio
import json
import runpy
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from fakes import PKG, TEST_PRICING
from freehand.runtime.agent import Agent


@pytest.fixture
def harbor_agent(monkeypatch):
    class BaseAgent:
        def __init__(self, logs_dir, model_name, *args, **kwargs):
            self.logs_dir = logs_dir
            self.model_name = model_name

    monkeypatch.setitem(sys.modules, "harbor.agents.base", SimpleNamespace(BaseAgent=BaseAgent))
    monkeypatch.setitem(sys.modules, "harbor.environments.base", SimpleNamespace(BaseEnvironment=object))
    monkeypatch.setitem(sys.modules, "harbor.models.agent.context", SimpleNamespace(AgentContext=object))
    return runpy.run_path(str(PKG / "integrations" / "harbor.py"))["FreehandAgent"]


def report(adapter, usage):
    agent = Agent(adapter.logs_dir / "session")
    agent.cfg.update(adapter._config())
    agent.account({"usage": usage})
    adapter._context = SimpleNamespace()
    result = SimpleNamespace(return_code=0, stdout=json.dumps(agent.meta))
    asyncio.run(adapter._refresh(SimpleNamespace(exec=AsyncMock(return_value=result))))
    return adapter._context


def test_model_rates_include_cache_writes(harbor_agent, tmp_path):
    adapter = harbor_agent(tmp_path, "anthropic/claude-opus-5-5")
    ctx = report(adapter, {"input_tokens": 100_000, "output_tokens": 2_000, "cost_usd": 1,
                           "input_tokens_details": {"cached_tokens": 80_000, "cache_write_tokens": 15_000}})
    assert ctx.cost_usd == pytest.approx(0.151)


def test_long_context_prices_apply_to_the_whole_request(harbor_agent, tmp_path):
    ctx = report(harbor_agent(tmp_path, "gpt-6-astra"), {"input_tokens": 300_000})
    assert ctx.cost_usd == pytest.approx(6)


@pytest.mark.parametrize("prices", [TEST_PRICING, json.dumps(TEST_PRICING)])
def test_explicit_prices_override_model_rates(harbor_agent, tmp_path, prices):
    adapter = harbor_agent(tmp_path, "gpt-6-astra", pricing_per_token=prices)
    assert report(adapter, {"input_tokens": 300_000}).cost_usd == pytest.approx(3)


@pytest.mark.parametrize("cost", [None, 0.0, 0.42])
def test_unpriced_model_distinguishes_unknown_from_reported_zero(harbor_agent, tmp_path, cost):
    usage = {"input_tokens": 1000}
    if cost is not None:
        usage["cost_usd"] = cost
    ctx = report(harbor_agent(tmp_path, "unpriced-test-model"), usage)
    assert ctx.cost_usd == ctx.metadata["cost_usd"] == cost
    assert ctx.n_input_tokens == 1000
