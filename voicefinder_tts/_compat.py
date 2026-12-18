# Derived from fish-audio-hermes (fish_audio/_compat.py), Copyright 2026 39 AI, Inc.,
# licensed under the Apache License, Version 2.0. See NOTICE.
"""Unit-testable without Hermes; inside Hermes the real ABC is used."""

try:
    from agent.tts_provider import TTSProvider
except ImportError:  # outside Hermes (unit tests)
    class TTSProvider:  # type: ignore[no-redef]
        streams_pcm = False
        stream_sample_rate = None

        def list_voices(self):
            return []

        def default_voice(self):
            voices = self.list_voices()
            return voices[0].get("id") if voices else None
