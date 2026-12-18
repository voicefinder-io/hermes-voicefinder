# hermes-voicefinder

[Voicefinder](https://voicefinder.io) text-to-speech for [Hermes Agent](https://github.com/NousResearch/hermes-agent).

The plugin adds `voicefinder` as a `text_to_speech` provider. It uses Voicefinder's Voyager 1 model: 800+ voices in 55+ languages and accents (US, British, Australian and Indian English, Spanish from Spain and Latin America, Brazilian Portuguese, French, German, Catalan…), emotion tags such as `[cheerful]` or `[whispers]`, and a read-style hint in your own words. Every clip carries an AudioSeal watermark and C2PA Content Credentials.

This plugin is built and maintained by Voicefinder, the company behind the API.

## Install

```bash
hermes plugins install voicefinder-io/hermes-voicefinder --enable
```

Hermes asks for `VOICEFINDER_API_KEY` during the install. Create a key at <https://voicefinder.io/en/developers>. You can change it later with `hermes plugins config voicefinder` or in the Desktop app under **Settings → Plugins → Voicefinder**.

Then point Hermes at the provider in `~/.hermes/config.yaml`:

```yaml
tts:
  provider: voicefinder
```

or pick **Voicefinder** in `hermes tools` → Text-to-speech, where the voice list comes from the API.

The plugin needs nothing besides Hermes itself: it uses the `httpx` that ships with Hermes core.

## Settings

Set these with `hermes plugins config voicefinder` (stored under `plugins.entries.voicefinder.settings`) or under `tts.voicefinder` in `config.yaml`. `tts.voicefinder` wins when both are set.

| Setting | What it does |
|---|---|
| `voice` | `voice_id` from the voice picker or `GET /v1/voices`. Empty = Abigail (English, United States) |
| `language` | Language of the text: `en`, `es`, `pt-BR`… Empty = the voice's own language |
| `speed` | 0.85 to 1.25. Overrides the global `tts.speed`; values outside the range are clamped |
| `style_id` | One of the voice's recorded styles (`styles` in `GET /v1/voices`) |
| `emotion_intensity` | How strongly emotion tags come through, 1 to 6 |
| `instruct` | A read-style hint in your own words, up to 100 characters ("warm, unhurried") |
| `streaming` | `auto` (default) or `off`; see [Spoken replies](#spoken-replies) |
| `base_url` | API endpoint; leave the default unless Voicefinder support says otherwise |

```yaml
tts:
  provider: voicefinder
  voicefinder:
    voice: ece473e1-5f02-44b3-9042-3f25d79f6679   # Abigail, English (United States)
    language: en
    speed: 1.05
    instruct: "warm, unhurried"
```

`tts.voice` is used too when it holds a Voicefinder `voice_id`; a voice name left over from another provider is ignored with a warning.

### Emotion tags

Write tags in square brackets at the start of a sentence. They steer the delivery and are not read aloud:

```text
[cheerful] Good news: your build passed. [whispers] Don't tell the others yet.
```

Ask your model to use them in its replies, for example in your persona prompt.

## Audio formats

The API serves MP3 and WAV only, because every file carries C2PA Content Credentials and Opus or raw PCM files cannot hold them.

| Hermes asks for | The plugin writes |
|---|---|
| `mp3` | MP3 (the API currently returns 48 kHz) |
| `wav`, `flac` | WAV, 44.1 kHz 16-bit (`.wav` extension) |
| `ogg`, `opus` | MP3 (`.mp3` extension) |

`voice_compatible` is `False`, so on Telegram and other platforms with voice bubbles the reply arrives as an audio attachment.

## Spoken replies

In voice mode (CLI/TUI, desktop read-aloud, gateway streaming audio) the plugin joins Hermes's streaming path: Hermes splits the reply into sentences and the plugin returns 16-bit mono PCM at 24 kHz for each one. It requests a WAV and walks its RIFF chunks, so the C2PA chunk is never played as noise.

**Latency is per sentence, not per word.** The API renders and marks a whole sentence before it sends the first byte, because the Content Credentials are signed over the complete file. The first audio of a reply arrives once its first sentence is ready. In our tests from Europe (December 2026) a sentence of 5 to 60 characters took 1.8 to 2.5 seconds to its first byte; it varies with length, load and your network. Set `streaming: off` to send one request per reply instead.

Real-time streaming (Pulsar) is not part of this plugin.

## Voices and languages

Listing voices is free and costs no credits. The picker in `hermes tools` shows the whole catalogue with language, accent and gender. To search it yourself:

```bash
curl -s "https://api.voicefinder.io/v1/voices?language=es&page_size=20" \
  -H "xi-api-key: $VOICEFINDER_API_KEY"
```

Browse and listen at <https://voicefinder.io>.

## Disclosure

- **Network:** each synthesis sends the text and your settings to `https://api.voicefinder.io/v1/text-to-speech/{voice_id}/stream`; the voice picker calls `GET https://api.voicefinder.io/v1/voices`. Nothing else is contacted. `register()` makes no network calls.
- **Credentials:** the key is read only through Hermes's `agent.secret_scope.get_secret("VOICEFINDER_API_KEY")`, in the active profile. It is sent only in the `xi-api-key` header to the configured base URL, redirects are not followed, and error messages never include it.
- **Cost:** synthesis spends credits from your Voicefinder account. Listing voices is free.
- **Data:** Voicefinder processes the text to produce the audio. See <https://voicefinder.io/legal/privacy-ai>.
- **Marking:** every clip carries an AudioSeal watermark and C2PA Content Credentials stating it was generated with AI.

## Development

```bash
python -m venv .venv && . .venv/bin/activate
pip install pytest httpx pyyaml
pytest -q
```

The live tests call the real API and spend a few credits:

```bash
VOICEFINDER_LIVE=1 VOICEFINDER_API_KEY=vf_... pytest -q tests/test_live.py
```

Validate against your Hermes install:

```bash
hermes plugins validate . --install-deps
hermes plugins doctor . --ci
```

## License

Apache-2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE): the plugin layout follows [fish-audio-hermes](https://github.com/fishaudio/fish-audio-hermes) (Apache-2.0).
