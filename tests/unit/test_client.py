"""Offline unit tests for the generation client (issue #6).

No network and no real keys: dummy env vars only, and every generation call
uses dry_run=True, which returns the request shape without sending it.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "scripts"))

import supercmo_env  # noqa: E402
from supercmo_skills import client  # noqa: E402

_KEYS = (
    "WAVESPEED_API_KEY",
    "FAL_KEY",
    "ELEVENLABS_API_KEY",
    "GEMINI_API_KEY",
    "FIRECRAWL_API_KEY",
    "SUPERCMO_API_KEY",
    "SUPERCMO_MEDIA_PROVIDER",
)


@pytest.fixture(autouse=True)
def clean_keys(monkeypatch):
    # Route lookups re-read ~/.supercmo/.env; keep the developer's real key
    # file from repopulating the dummy states built here.
    monkeypatch.setattr(supercmo_env, "reload_keys", lambda: None)
    for key in _KEYS:
        monkeypatch.delenv(key, raising=False)


# --- route resolution -------------------------------------------------------

def test_route_byok_is_direct(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "dummy-fal")
    assert supercmo_env.resolve_vendor_route("FAL_KEY") == ("direct", None)


def test_route_byok_wins_over_proxy(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "dummy-fal")
    monkeypatch.setenv("SUPERCMO_API_KEY", "dummy-supercmo")
    assert supercmo_env.resolve_vendor_route("FAL_KEY") == ("direct", None)


def test_route_only_supercmo_key_is_proxy(monkeypatch):
    monkeypatch.setenv("SUPERCMO_API_KEY", "dummy-supercmo")
    assert supercmo_env.resolve_vendor_route("FAL_KEY") == ("proxy", "dummy-supercmo")


def test_route_no_key_is_none_with_hint():
    kind, hint = supercmo_env.resolve_vendor_route("FAL_KEY")
    assert kind == "none"
    assert "FAL_KEY" in hint
    assert "login" in hint


# --- dry_run request shapes, keys masked ------------------------------------

def test_image_dry_run_shape_and_masked_key(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "dummy-fal-secret")
    result = client.image_generate("a cat", model="nano-banana", dry_run=True)
    assert result["ok"] is True
    assert result["_dry_run"] is True
    assert result["route"] == "fal"
    request = result["request"]
    assert request["method"] == "POST"
    assert request["url"].startswith("https://fal.run/")
    assert request["headers"]["Authorization"] == "Key ***"
    assert request["body"]["prompt"] == "a cat"
    assert "dummy-fal-secret" not in repr(result)


def test_video_dry_run_shape_and_masked_key(monkeypatch):
    monkeypatch.setenv("FAL_KEY", "dummy-fal-secret")
    result = client.video_generate("a cat", model="seedance-2.0", dry_run=True)
    assert result["ok"] is True
    assert result["_dry_run"] is True
    assert result["route"] == "fal"
    request = result["request"]
    assert request["method"] == "POST"
    assert request["url"].startswith("https://queue.fal.run/")
    assert request["headers"]["Authorization"] == "Key ***"
    assert request["body"]["prompt"] == "a cat"
    assert "dummy-fal-secret" not in repr(result)


def test_text_to_speech_dry_run_shape_and_masked_key(monkeypatch):
    # The client's text-to-speech entry point is audio_generate.
    monkeypatch.setenv("ELEVENLABS_API_KEY", "dummy-elevenlabs-secret")
    result = client.audio_generate("hello", voice="V" * 20, dry_run=True)
    assert result["ok"] is True
    assert result["_dry_run"] is True
    assert result["route"] == "elevenlabs"
    request = result["request"]
    assert request["method"] == "POST"
    assert "/text-to-speech/" in request["url"]
    assert request["headers"]["xi-api-key"] == "***"
    assert request["body"]["text"] == "hello"
    assert "dummy-elevenlabs-secret" not in repr(result)


def test_proxy_dry_run_shape_and_masked_key(monkeypatch):
    monkeypatch.setenv("SUPERCMO_API_KEY", "dummy-supercmo-secret")
    result = client.image_generate("a cat", model="nano-banana", dry_run=True)
    assert result["ok"] is True
    assert result["route"] == "proxy"
    # proxy_spec masks the key behind the env-var name as a placeholder.
    assert result["request"]["headers"]["Authorization"] == "Bearer " + "SUPERCMO" + "_API_KEY"
    assert "dummy-supercmo-secret" not in repr(result)


# --- validation errors ------------------------------------------------------

def test_unsupported_aspect_ratio():
    result = client.image_generate("x", aspect_ratio="7:3", dry_run=True)
    assert result["ok"] is False
    assert "aspect_ratio" in result["error"]
    assert "16:9" in result["supported"]


def test_unsupported_resolution():
    result = client.image_generate("x", resolution="8k", dry_run=True)
    assert result["ok"] is False
    assert "resolution" in result["error"]
    assert result["supported"]


def test_unsupported_format():
    result = client.audio_generate("hi", voice="V" * 20, format="flac", dry_run=True)
    assert result["ok"] is False
    assert "format" in result["error"]
    assert "mp3" in result["supported"]
