"""Real API calls; run with VOICEFINDER_LIVE=1 and VOICEFINDER_API_KEY set. Spends a few credits."""

import os
import wave
from pathlib import Path

import pytest

from voicefinder.voicefinder_tts.provider import VoicefinderTTSProvider

pytestmark = pytest.mark.skipif(os.environ.get("VOICEFINDER_LIVE") != "1", reason="set VOICEFINDER_LIVE=1")
OUT = Path(os.environ.get("VOICEFINDER_LIVE_OUT", "live-output"))


@pytest.fixture(autouse=True)
def no_hermes_config(monkeypatch):
    from voicefinder.voicefinder_tts import settings

    monkeypatch.setattr(settings, "_config", lambda: {})


def test_live_synthesize_mp3():
    OUT.mkdir(parents=True, exist_ok=True)
    path = VoicefinderTTSProvider().synthesize(
        "[cheerful] Hi, this is Voicefinder speaking through Hermes Agent. Every clip carries a watermark "
        "and Content Credentials.", str(OUT / "hermes-voicefinder.mp3"))
    data = Path(path).read_bytes()
    assert data[:3] == b"ID3" or data[:2] == b"\xff\xfb"
    assert len(data) > 20_000


def test_live_stream_pcm():
    OUT.mkdir(parents=True, exist_ok=True)
    pcm = b"".join(VoicefinderTTSProvider().stream("Streaming one sentence at a time.", format="pcm"))
    assert len(pcm) > 24000  # more than half a second of 24 kHz mono int16
    with wave.open(str(OUT / "hermes-voicefinder-stream-24k.wav"), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(24000)
        out.writeframes(pcm)


def test_live_list_voices():
    voices = VoicefinderTTSProvider().list_voices()
    assert len(voices) > 100
    assert all(v["id"] and v["display"] for v in voices)
