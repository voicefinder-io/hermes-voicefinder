<!-- Title: plugin-catalog: add voicefinder (Voicefinder text-to-speech) -->

## What this adds

One file, `plugin-catalog/voicefinder.yaml`, listing [hermes-voicefinder](https://github.com/voicefinder-io/hermes-voicefinder) at commit `REPLACE_WITH_40_CHAR_COMMIT_SHA` (version 0.1.0).

The plugin is built and maintained by Voicefinder, the company behind the API (submitted from the vendor's own account, rule 5). It adds `voicefinder` as a `text_to_speech` provider using Voicefinder's Voyager 1 model: 800+ voices in 55+ languages and accents, emotion tags such as `[cheerful]` or `[whispers]`, and a short read-style hint. Every clip carries an AudioSeal watermark and C2PA Content Credentials.

## Hermes surfaces used

- `ctx.register_tts_provider()` with a `TTSProvider` subclass: `synthesize()`, `list_voices()` (feeds the `hermes tools` picker), `list_models()`, `get_setup_schema()`, `is_available()`.
- The streaming voice path: `streams_pcm` + `stream_sample_rate = 24000` + `stream(format="pcm")`. Each call is an independent HTTP request, so concurrent calls for consecutive sentences are safe. Users can turn it off with the `streaming: off` setting.
- `voice_compatible = False`: the API serves MP3 and WAV only, so replies go out as audio attachments.
- Settings through `config_schema` (`plugins.entries.voicefinder.settings`) and the optional `tts.voicefinder` block, read with `hermes_cli.config.load_config_readonly()`.
- No tools, hooks, middleware, commands, skills, Desktop code or capabilities. `register()` is import-light and opens no sockets.

## Disclosure (rule 13)

- **Network:** each synthesis sends the text and the user's settings (voice, language, speed, style, emotion intensity, read-style hint) to `POST https://api.voicefinder.io/v1/text-to-speech/{voice_id}/stream`. The voice picker calls `GET https://api.voicefinder.io/v1/voices`. A user may set another `base_url`; it must be `https` (plain `http` only on loopback). Redirects are not followed.
- **Credentials (rule 11):** `VOICEFINDER_API_KEY` is declared in `requires_env` and as a `secret` in `config_schema`, and read only with `agent.secret_scope.get_secret()`. It is sent only in the `xi-api-key` header and redacted from error messages. The plugin reads no `.env` or credential files.
- **Cost:** synthesis spends credits from the user's Voicefinder account. Listing voices is free.
- **Files:** writes only the audio file at the `output_path` Hermes passes (through a `.part` file renamed into place).
- **No** shell commands, subprocesses, background threads or processes, self-updating code, or telemetry.
- **Dependencies:** none declared (`dependencies = []`); it uses the `httpx` in Hermes core.

## Compatibility (rule 14)

`requires_hermes: ">=0.21.5"` in both the entry and `plugin.yaml`. Tested with Hermes main at `89e78672` (pyproject 1.0.6, 18 Dec 2026), Python 3.14: the real `text_to_speech` tool wrote an MP3 through the plugin, and `_plugin_pcm_streaming_provider` picked it for streaming at 24 kHz.

## Validation

```
hermes plugins validate <checkout at the pinned sha> --install-deps
✓ manifest, manifest fields, requires_hermes, config schema, requires_env, oauth
✓ loadable, python dependencies (none declared), capability probe
✓ declared tools / hooks / middleware match registrations, built-in tool collisions
✓ security scan — safe, no core override
Validation passed.

hermes plugins doctor <checkout> --ci
OK: runtime discovery, manifest parsing, import, and registration passed
```

Unit tests: `pytest -q` (31 passed). Live tests against the production API: MP3 synthesis, 24 kHz PCM streaming, and the voice list (3 passed).
