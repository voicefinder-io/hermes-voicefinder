"""Fixtures. The plugin directory is imported as a package named ``voicefinder``, as Hermes does."""

from __future__ import annotations

import importlib.util
import struct
import sys
from pathlib import Path
from typing import Any

import pytest

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


def _load_plugin():
    if "voicefinder" in sys.modules:
        return sys.modules["voicefinder"]
    spec = importlib.util.spec_from_file_location(
        "voicefinder", PLUGIN_ROOT / "__init__.py", submodule_search_locations=[str(PLUGIN_ROOT)])
    module = importlib.util.module_from_spec(spec)
    sys.modules["voicefinder"] = module
    spec.loader.exec_module(module)
    return module


plugin = _load_plugin()


class FakeCtx:
    def __init__(self) -> None:
        self.tts_providers: list[Any] = []

    def register_tts_provider(self, provider: Any) -> None:
        self.tts_providers.append(provider)


@pytest.fixture
def ctx() -> FakeCtx:
    return FakeCtx()


@pytest.fixture
def config(monkeypatch):
    """Set what load_config would return; the key comes from VOICEFINDER_API_KEY outside Hermes."""
    from voicefinder.voicefinder_tts import settings

    state: dict[str, Any] = {}
    monkeypatch.setattr(settings, "_config", lambda: state)
    monkeypatch.setenv("VOICEFINDER_API_KEY", "vf_test_key_123")
    return state


def build_wav(pcm: bytes, *, rate: int = 24000, channels: int = 1, extra_after: bytes = b"",
              extra_before: bytes = b"", data_size: int | None = None) -> bytes:
    fmt = struct.pack("<HHIIHH", 1, channels, rate, rate * channels * 2, channels * 2, 16)
    body = b"WAVE" + extra_before + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    body += b"data" + struct.pack("<I", len(pcm) if data_size is None else data_size) + pcm
    if len(pcm) % 2:
        body += b"\x00"
    body += extra_after
    return b"RIFF" + struct.pack("<I", len(body)) + body


def chunk(chunk_id: bytes, payload: bytes) -> bytes:
    out = chunk_id + struct.pack("<I", len(payload)) + payload
    return out + (b"\x00" if len(payload) % 2 else b"")
