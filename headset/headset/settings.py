"""
settings.py
===========
Persisted user settings for the Barracuda X Chroma toolkit.

Stored as JSON in ~/.config/barracuda-gui.json. The headset does not keep
these values itself, so whatever writes a setting is also the component that
re-applies it on the next start — the GUI on launch, the sidetone daemon on
boot.

Keys written by the current GUI:
    sidetone_volume  int    0-100, absent until the user picks one
    sidetone_mode    str    "auto" | "on" | "off"
"""
import json
import os
from pathlib import Path

CONFIG_PATH = Path.home() / ".config" / "barracuda-gui.json"

DEFAULTS = {
    "sidetone_mode": "auto",
    "lights_on": False,
    "color_hex": "#00ccff",
    "eq_mode": "game",
}

SIDETONE_MODES = ("auto", "on", "off")


def _clamp_volume(value):
    try:
        return max(0, min(100, int(value)))
    except (TypeError, ValueError):
        return 80


def raw() -> dict:
    """Whatever is on disk, without defaults."""
    try:
        data = json.loads(CONFIG_PATH.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def load() -> dict:
    """Return the stored settings merged over the defaults."""
    data = dict(DEFAULTS)
    data.update(raw())
    if "sidetone_volume" in data:
        data["sidetone_volume"] = _clamp_volume(data["sidetone_volume"])
    if data.get("sidetone_mode") not in SIDETONE_MODES:
        data["sidetone_mode"] = DEFAULTS["sidetone_mode"]
    return data


def save(**changes) -> dict:
    """Merge changes into the stored settings and write them back."""
    data = raw()
    data.update(changes)
    if "sidetone_volume" in data:
        data["sidetone_volume"] = _clamp_volume(data["sidetone_volume"])
    if data.get("sidetone_mode") not in SIDETONE_MODES:
        data["sidetone_mode"] = DEFAULTS["sidetone_mode"]

    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG_PATH.parent / (CONFIG_PATH.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n")
    os.replace(tmp, CONFIG_PATH)
    return load()
