# Changelog

## 0.1.0 (unreleased)

- `voicefinder` text-to-speech provider for Hermes Agent, with Voyager 1.
- MP3 and WAV output; other requested formats fall back to the closest one with the right extension.
- Sentence-by-sentence PCM for Hermes's streaming voice path (24 kHz, C2PA chunk skipped).
- Voice picker fed by `GET /v1/voices` (free), cached for ten minutes.
- Settings: voice, language, speed, style, emotion intensity, read-style hint, streaming, base URL.
