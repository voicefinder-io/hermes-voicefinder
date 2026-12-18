import json
import socket
from pathlib import Path

import httpx
import pytest

from conftest import build_wav, chunk, plugin
from voicefinder.voicefinder_tts import client, settings
from voicefinder.voicefinder_tts.provider import VoicefinderTTSProvider

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\xff\xfb" * 200


@pytest.fixture
def api(monkeypatch):
    """Answer the plugin's HTTP calls with ``api.handler`` and record every request."""

    class Api:
        requests: list[httpx.Request] = []
        handler = staticmethod(lambda request: httpx.Response(200, content=MP3,
                                                              headers={"content-type": "audio/mpeg"}))

    real_client = httpx.Client

    def fake_client(*args, **kwargs):
        def handle(request):
            Api.requests.append(request)
            return Api.handler(request)
        kwargs["transport"] = httpx.MockTransport(handle)
        return real_client(*args, **kwargs)

    Api.requests = []
    monkeypatch.setattr(httpx, "Client", fake_client)
    return Api


def test_register_is_network_free(ctx, monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("register opened a socket")

    monkeypatch.setattr(socket, "socket", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    plugin.register(ctx)
    [provider] = ctx.tts_providers
    assert provider.name == "voicefinder"
    assert provider.display_name == "Voicefinder"
    assert provider.voice_compatible is False


def test_register_without_tts_hook_does_not_fail():
    plugin.register(object())


def test_manifest_declares_what_register_does():
    import yaml

    manifest = yaml.safe_load((Path(plugin.__file__).parent / "plugin.yaml").read_text())
    assert manifest["name"] == "voicefinder"
    assert manifest["provides_tools"] == [] and manifest["provides_hooks"] == []
    assert manifest["requires_env"][0]["name"] == settings.API_KEY_ENV
    assert manifest["config_schema"]["api_key"]["env"] == settings.API_KEY_ENV
    assert manifest["version"] == plugin.voicefinder_tts.__version__


def test_synthesize_mp3_request(tmp_path, config, api):
    out = tmp_path / "reply.mp3"
    path = VoicefinderTTSProvider().synthesize("[cheerful] Hello there.", str(out))
    assert path == str(out) and out.read_bytes() == MP3
    [request] = api.requests
    assert request.method == "POST"
    assert request.url.path == f"/v1/text-to-speech/{settings.DEFAULT_VOICE}/stream"
    assert request.url.params["output_format"] == "mp3_44100_128"
    assert request.headers["xi-api-key"] == "vf_test_key_123"
    assert request.headers["user-agent"].startswith("hermes-voicefinder/")
    assert json.loads(request.content) == {"text": "[cheerful] Hello there.", "model_id": "voyager-1"}


def test_settings_layers_and_ranges(tmp_path, config, api):
    voice = "0f3c1a2b-1111-4222-8333-944455556666"
    config["tts"] = {"speed": 2.0, "voicefinder": {"language": "es", "speed": 1.1, "instruct": "x" * 150}}
    config["plugins"] = {"entries": {"voicefinder": {"settings": {
        "voice": voice, "emotion_intensity": 9, "style_id": "st_1", "speed": 0.5}}}}
    VoicefinderTTSProvider().synthesize("Hola.", str(tmp_path / "a.mp3"), speed=1.0)
    [request] = api.requests
    assert voice in request.url.path
    body = json.loads(request.content)
    assert body["language"] == "es"
    assert body["voice_settings"] == {"speed": 1.1}  # tts.voicefinder wins over the global speed
    assert body["emotion_intensity"] == 6.0  # clamped
    assert body["style_id"] == "st_1"
    assert len(body["instruct"]) == 100


def test_call_voice_must_be_a_voicefinder_id(tmp_path, config, api):
    provider = VoicefinderTTSProvider()
    provider.synthesize("Hi.", str(tmp_path / "a.mp3"), voice="en-US-AriaNeural")
    provider.synthesize("Hi.", str(tmp_path / "b.mp3"), voice="0F3C1A2B-1111-4222-8333-944455556666")
    assert settings.DEFAULT_VOICE in api.requests[0].url.path
    assert "0F3C1A2B-1111-4222-8333-944455556666" in api.requests[1].url.path


@pytest.mark.parametrize("name,fmt,api_format,suffix", [
    ("a.wav", "mp3", "wav_44100", ".wav"),
    ("a.flac", "flac", "wav_44100", ".wav"),
    ("a.ogg", "opus", "mp3_44100_128", ".mp3"),
    ("a", "wav", "wav_44100", ".wav"),
    ("a", "aiff", "mp3_44100_128", ".mp3"),
])
def test_unsupported_formats_get_the_closest_one(tmp_path, config, api, name, fmt, api_format, suffix):
    api.handler = staticmethod(lambda r: httpx.Response(200, content=b"RIFF....", headers={"content-type": "audio/wav"}))
    path = VoicefinderTTSProvider().synthesize("Hi.", str(tmp_path / name), format=fmt)
    assert Path(path).suffix == suffix and Path(path).exists()
    assert api.requests[0].url.params["output_format"] == api_format


def test_missing_key(tmp_path, config, monkeypatch, api):
    monkeypatch.delenv("VOICEFINDER_API_KEY")
    provider = VoicefinderTTSProvider()
    assert provider.is_available() is False
    with pytest.raises(ValueError, match="VOICEFINDER_API_KEY"):
        provider.synthesize("Hi.", str(tmp_path / "a.mp3"))
    assert provider.list_voices() == []
    assert api.requests == []


def test_empty_text(tmp_path, config, api):
    with pytest.raises(ValueError, match="empty"):
        VoicefinderTTSProvider().synthesize("  ", str(tmp_path / "a.mp3"))


def test_api_error_is_readable_and_never_shows_the_key(tmp_path, config, api):
    body = {"error": {"status": 401, "message": "Invalid key vf_test_key_123"},
            "detail": {"type": "authentication_error", "code": "invalid_api_key",
                       "message": "Invalid key vf_test_key_123", "request_id": "req_42"}}
    api.handler = staticmethod(lambda r: httpx.Response(401, json=body))
    with pytest.raises(client.VoicefinderError) as info:
        VoicefinderTTSProvider().synthesize("Hi.", str(tmp_path / "a.mp3"))
    error = info.value
    assert (error.status, error.code, error.request_id) == (401, "invalid_api_key", "req_42")
    assert "vf_test_key_123" not in str(error) and "[redacted]" in str(error)
    assert not (tmp_path / "a.mp3").exists()


def test_non_audio_response_is_rejected(tmp_path, config, api):
    api.handler = staticmethod(lambda r: httpx.Response(200, text="<html>", headers={"content-type": "text/html"}))
    with pytest.raises(client.VoicefinderError, match="expected audio"):
        VoicefinderTTSProvider().synthesize("Hi.", str(tmp_path / "a.mp3"))


def test_base_url_must_be_https(config):
    config["plugins"] = {"entries": {"voicefinder": {"settings": {"base_url": "http://example.com/v1"}}}}
    with pytest.raises(ValueError, match="https"):
        settings.resolve()
    config["plugins"]["entries"]["voicefinder"]["settings"]["base_url"] = "http://127.0.0.1:8080/v1/"
    assert settings.resolve()["base_url"] == "http://127.0.0.1:8080/v1"


def test_stream_yields_pcm_without_the_c2pa_chunk(config, api):
    pcm = bytes(range(200)) * 10
    wav = build_wav(pcm, rate=24000, extra_after=chunk(b"C2PA", b"\x07" * 501))
    api.handler = staticmethod(lambda r: httpx.Response(200, content=wav, headers={"content-type": "audio/wav"}))
    provider = VoicefinderTTSProvider()
    assert provider.streams_pcm is True and provider.stream_sample_rate == 24000
    out = b"".join(provider.stream("Hi.", format="pcm"))
    assert out == pcm
    assert api.requests[0].url.params["output_format"] == "wav_24000"


def test_stream_rejects_unexpected_rate(config, api):
    wav = build_wav(b"\x00\x01" * 100, rate=44100)
    api.handler = staticmethod(lambda r: httpx.Response(200, content=wav, headers={"content-type": "audio/wav"}))
    with pytest.raises(client.VoicefinderError, match="expected 24000"):
        list(VoicefinderTTSProvider().stream("Hi.", format="pcm"))


def test_stream_only_pcm_and_can_be_switched_off(config):
    provider = VoicefinderTTSProvider()
    with pytest.raises(NotImplementedError):
        list(provider.stream("Hi.", format="mp3"))
    config["plugins"] = {"entries": {"voicefinder": {"settings": {"streaming": "off"}}}}
    assert provider.streams_pcm is False


def test_list_voices_pages_and_maps(config, api):
    pages = {
        None: {"voices": [{"voice_id": "v1", "name": "Abigail", "language": "English (United States)",
                           "languages": ["en"], "gender": "female", "labels": {"accent": "American"},
                           "preview_url": "https://cdn.example/v1.mp3"}],
               "has_more": True, "next_page_token": "p2"},
        "p2": {"voices": [{"voice_id": "v2", "name": "Lucía", "languages": ["es"]}, {"name": "no id"}],
               "has_more": False},
    }
    api.handler = staticmethod(lambda r: httpx.Response(200, json=pages[r.url.params.get("next_page_token")]))
    provider = VoicefinderTTSProvider()
    voices = provider.list_voices()
    assert voices == [
        {"id": "v1", "display": "Abigail — English (United States) (American)", "language": "en",
         "gender": "female", "preview_url": "https://cdn.example/v1.mp3"},
        {"id": "v2", "display": "Lucía", "language": "es"},
    ]
    assert all(r.url.path == "/v1/voices" for r in api.requests)
    assert provider.list_voices() == voices and len(api.requests) == 2  # cached


def test_list_voices_failure_returns_empty(config, api):
    api.handler = staticmethod(lambda r: httpx.Response(500, json={"error": {"message": "boom"}}))
    assert VoicefinderTTSProvider().list_voices() == []


def test_models_and_setup_schema():
    provider = VoicefinderTTSProvider()
    assert provider.default_model() == "voyager-1"
    assert provider.list_models()[0]["id"] == "voyager-1"
    assert provider.default_voice() == settings.DEFAULT_VOICE
    assert provider.get_setup_schema()["env_vars"][0]["key"] == "VOICEFINDER_API_KEY"
