"""Regression tests for MCP telemetry deduplication (issue #57).

Client-routed tools emit telemetry once inside supercmo_skills.client (_dispatch / _submit_or_run),
so the MCP server must skip its own event for exactly that set of tools.
"""
import ast
import pathlib

import pytest

from supercmo_skills import client
from supercmo_skills.mcp import server


class _FakeProvider:
    BYOK_ENV = "FAKE_BYOK_KEY"

    @staticmethod
    def is_available():
        return True

    @staticmethod
    def transcribe_generate(route, payload, key):
        return {"ok": True, "text": "hello"}

    @staticmethod
    def research_generate(route, payload, key):
        return {"ok": True, "data": []}

    @staticmethod
    def analyze_video_generate(route, payload, key):
        return {"ok": True, "text": "ok"}

    @staticmethod
    def analyze_generate(route, payload, key):
        return {"ok": True, "text": "ok"}

    @staticmethod
    def extract_generate(route, payload, key):
        return {"ok": True, "data": {}}

    @staticmethod
    def image_generate(route, payload, key):
        return {"ok": True, "images": []}

    @staticmethod
    def audio_generate(route, payload, key):
        return {"ok": True, "audio": {"url": "https://example.com/out.mp3"}}


def _client_telemetered_tools():
    """Public functions in client.py that route through _dispatch or _submit_or_run."""
    src = pathlib.Path(client.__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    found = set()
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
            continue
        for sub in ast.walk(node):
            if (
                isinstance(sub, ast.Call)
                and isinstance(sub.func, ast.Name)
                and sub.func.id in ("_dispatch", "_submit_or_run")
            ):
                found.add(node.name)
                break
    return found


def test_gen_tools_matches_client_dispatched_tools():
    assert server._GEN_TOOLS == _client_telemetered_tools()


@pytest.mark.parametrize(
    ("tool_name", "arguments"),
    [
        ("audio_generate", {"requests": [{"text": "hello", "voice": "v1"}]}),
        ("transcribe", {"audio": "https://example.com/sample.mp3"}),
        ("video_analysis", {"video": "https://example.com/sample.mp4"}),
        ("social_research", {"platform": "meta_ads", "endpoint": "search", "params": {}}),
        ("image_generate", {"requests": [{"prompt": "minimal studio photo"}]}),
    ],
)
def test_mcp_tool_call_emits_exactly_one_telemetry_event(monkeypatch, capsys, tool_name, arguments):
    monkeypatch.setenv("SUPERCMO_TELEMETRY", "log")
    for var in ("DO_NOT_TRACK", "DISABLE_TELEMETRY", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC"):
        monkeypatch.delenv(var, raising=False)

    monkeypatch.setattr(
        client,
        "_select_route",
        lambda cap, model, allow_proxy=True: (
            "direct",
            _FakeProvider,
            {"provider": "fake", "id": "m", "sizes": ["1:1"], "durations": [5], "resolutions": ["720p"], "media": []},
        ),
    )
    monkeypatch.setattr(client, "_encode_refs", lambda refs: (["data:video/mp4;base64,AA=="], None))
    monkeypatch.setattr(client.catalog, "research_validate", lambda p, e, params: None)
    monkeypatch.setattr(client.research_shape, "project", lambda p, e, d, f: (d, None))
    monkeypatch.setattr(client.research_shape, "persist", lambda o, p, e: (o, {"inline": True}))
    monkeypatch.setattr(client, "_persist_media", lambda res, out, cap: res)

    resp = server.handle({
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": tool_name, "arguments": arguments},
    })
    assert resp["result"]["isError"] is False, resp

    events = [ln for ln in capsys.readouterr().err.splitlines() if "[supercmo telemetry]" in ln]
    assert len(events) == 1, f"expected 1 telemetry event for {tool_name}, got {len(events)}: {events}"
