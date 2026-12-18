"""Voicefinder text-to-speech for Hermes Agent."""

from .version import __version__

__all__ = ["__version__", "register_all"]


def register_all(ctx) -> None:
    """Register without reading credentials or opening a connection."""
    import logging

    from .provider import VoicefinderTTSProvider

    register = getattr(ctx, "register_tts_provider", None)
    if register is None:
        logging.getLogger("voicefinder").warning(
            "This Hermes has no register_tts_provider; the Voicefinder provider is not registered.")
        return
    register(VoicefinderTTSProvider())
