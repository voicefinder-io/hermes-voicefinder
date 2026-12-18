"""Voicefinder plugin for Hermes Agent.

``register`` stays import-light and network-free: ``hermes plugins doctor`` blocks sockets while
it runs, and the voice picker calls ``is_available`` on every paint.
"""

from __future__ import annotations

__all__ = ["register"]


def register(ctx) -> None:
    """Register the Voicefinder text-to-speech provider."""
    import importlib.util

    if importlib.util.find_spec("httpx") is None:
        raise RuntimeError("voicefinder needs httpx, which normally ships with Hermes core.")

    from .voicefinder_tts import register_all

    register_all(ctx)
