"""Where the plugin's settings and key come from.

Order for each call: the arguments Hermes passes (``tts.voice`` / ``tts.speed``), then
``tts.voicefinder.*`` in config.yaml, then the plugin's own settings
(``plugins.entries.voicefinder.settings``), then the defaults below.
"""

from __future__ import annotations

import logging
import math
import os
import re
from typing import Any

from .client import DEFAULT_BASE_URL, normalize_base_url

PLUGIN_ID = "voicefinder"
API_KEY_ENV = "VOICEFINDER_API_KEY"
DEFAULT_MODEL = "voyager-1"
# Abigail, English (United States). Other voices: the `hermes tools` picker or GET /v1/voices.
DEFAULT_VOICE = "ece473e1-5f02-44b3-9042-3f25d79f6679"
SPEED_RANGE = (0.85, 1.25)
EMOTION_RANGE = (1.0, 6.0)
INSTRUCT_MAX = 100
_VOICE_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")

log = logging.getLogger("voicefinder")


def api_key() -> str:
    """The key in the active Hermes profile's secret scope (never another profile's)."""
    try:
        from agent.secret_scope import UnscopedSecretError, get_secret
    except ImportError:  # outside Hermes (unit tests, scripts)
        return os.environ.get(API_KEY_ENV, "").strip()
    try:
        return (get_secret(API_KEY_ENV) or "").strip()
    except UnscopedSecretError:
        return ""


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _config() -> dict[str, Any]:
    try:
        from hermes_cli.config import load_config_readonly as load
    except ImportError:
        try:
            from hermes_cli.config import load_config as load
        except ImportError:
            return {}
    try:
        return _mapping(load())
    except Exception:
        return {}


def _layers() -> tuple[dict[str, Any], dict[str, Any]]:
    config = _config()
    nested = _mapping(_mapping(config.get("tts")).get(PLUGIN_ID))
    plugin = _mapping(_mapping(_mapping(_mapping(config.get("plugins")).get("entries")).get(PLUGIN_ID)).get("settings"))
    return nested, plugin


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _number(value: Any, low: float, high: float, name: str) -> float | None:
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        number = math.nan
    if not math.isfinite(number):
        log.warning("Ignoring Voicefinder %s %r: not a number.", name, value)
        return None
    if not low <= number <= high:
        clamped = min(max(number, low), high)
        log.info("Voicefinder %s %s is outside %s-%s; using %s.", name, number, low, high, clamped)
        return clamped
    return number


def is_voice_id(value: Any) -> bool:
    return isinstance(value, str) and bool(_VOICE_ID.match(value.strip()))


def streaming_enabled() -> bool:
    _, plugin = _layers()
    return str(plugin.get("streaming", "auto")).strip().lower() != "off"


def resolve(call_voice: Any = None, call_speed: Any = None) -> dict[str, Any]:
    """Everything one synthesis request needs except the key and the text."""
    nested, plugin = _layers()

    def pick(*names: str) -> Any:
        for layer in (nested, plugin):
            for name in names:
                if layer.get(name) not in (None, ""):
                    return layer[name]
        return None

    voice = None
    if call_voice is not None:
        if is_voice_id(call_voice):
            voice = call_voice.strip()
        else:
            # tts.voice may still hold another provider's voice name after a switch.
            log.warning("Ignoring tts.voice %r: not a Voicefinder voice id.", str(call_voice)[:40])
    voice = voice or _text(pick("voice", "voice_id")) or DEFAULT_VOICE
    model = DEFAULT_MODEL  # tts.model may name another provider's model; Voyager 1 is the only one here
    # tts.voicefinder.speed overrides the global tts.speed that Hermes passes in.
    own_speed = pick("speed")
    speed = _number(own_speed if own_speed is not None else call_speed, *SPEED_RANGE, "speed")
    if speed == 1.0:
        speed = None  # the API default; keeps the request minimal
    instruct = _text(pick("instruct"))
    return {
        "base_url": normalize_base_url(pick("base_url") or DEFAULT_BASE_URL),
        "voice": voice,
        "model": model,
        "language": _text(pick("language")),
        "speed": speed,
        "style_id": _text(pick("style_id", "style")),
        "emotion_intensity": _number(pick("emotion_intensity"), *EMOTION_RANGE, "emotion_intensity"),
        "instruct": instruct[:INSTRUCT_MAX] if instruct else None,
    }


def base_url() -> str:
    nested, plugin = _layers()
    return normalize_base_url(nested.get("base_url") or plugin.get("base_url") or DEFAULT_BASE_URL)
