"""Constants for the Sonos Intercom integration."""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "sonos_intercom"
NAME: Final = "Sonos Intercom"
VERSION: Final = "1.0.0"

STATIC_URL_BASE: Final = f"/{DOMAIN}"
CARD_FILENAME: Final = "sonos-intercom-card.js"
CARD_SCRIPT_URL: Final = f"{STATIC_URL_BASE}/{CARD_FILENAME}?v={VERSION}"

API_UPLOAD_PATH: Final = f"/api/{DOMAIN}/upload_clip"
API_CLIP_PATH: Final = f"/api/{DOMAIN}/clips/{{token}}.wav"
API_CHIME_PATH: Final = f"/api/{DOMAIN}/chimes/{{style}}.wav"

EVENT_INTERCOM: Final = f"{DOMAIN}_event"

# Configuration keys
CONF_KID_SPEAKERS: Final = "kid_speakers"
CONF_PARENT_SPEAKERS: Final = "parent_speakers"
CONF_NOTIFY_TARGETS: Final = "notify_targets"
CONF_TTS_ENTITY: Final = "tts_entity"
CONF_TTS_LANGUAGE: Final = "tts_language"
CONF_DEFAULT_VOLUME: Final = "default_volume"
CONF_MAX_VOLUME: Final = "max_volume"
CONF_PLAYBACK_MODE: Final = "playback_mode"
CONF_CHIME_STYLE: Final = "chime_style"
CONF_ANNOUNCE_REPLIES_ON_SPEAKERS: Final = "announce_replies_on_speakers"
CONF_PRESETS_JSON: Final = "presets_json"
CONF_KID_REPLIES_JSON: Final = "kid_replies_json"

# Playback modes
PLAYBACK_MODE_ANNOUNCE: Final = "announce"
PLAYBACK_MODE_SNAPSHOT: Final = "snapshot_restore"
PLAYBACK_MODES: Final = [
    PLAYBACK_MODE_ANNOUNCE,
    PLAYBACK_MODE_SNAPSHOT,
]

# Chime styles
CHIME_GENTLE: Final = "gentle"
CHIME_DOORBELL: Final = "doorbell"
CHIME_DINNER_BELL: Final = "dinner_bell"
CHIME_NONE: Final = "none"
CHIME_STYLES: Final = [
    CHIME_GENTLE,
    CHIME_DOORBELL,
    CHIME_DINNER_BELL,
    CHIME_NONE,
]

# Defaults
DEFAULT_VOLUME: Final = 40
DEFAULT_MAX_VOLUME: Final = 75
DEFAULT_PLAYBACK_MODE: Final = PLAYBACK_MODE_ANNOUNCE
DEFAULT_CHIME_STYLE: Final = CHIME_GENTLE
DEFAULT_ANNOUNCE_REPLIES: Final = False

MAX_HISTORY_ITEMS: Final = 20
MAX_UPLOAD_BYTES: Final = 10 * 1024 * 1024  # 10 MiB
CLIP_TTL_SECONDS: Final = 600  # 10 minutes
MAX_CACHED_CLIPS: Final = 25
TARGET_SAMPLE_RATE: Final = 24000

# Actions (services)
SERVICE_ANNOUNCE: Final = "announce"
SERVICE_PLAY_CLIP: Final = "play_clip"
SERVICE_KID_REPLY: Final = "kid_reply"

DEFAULT_FAMILY_PRESETS: Final[list[dict[str, str]]] = [
    {
        "id": "dinner",
        "label": "Dinner's Ready",
        "icon": "🍽️",
        "message": "Dinner is ready! Please wash your hands and come to the table.",
    },
    {
        "id": "school",
        "label": "Time for School",
        "icon": "🎒",
        "message": "Time to get shoes and backpacks on for school!",
    },
    {
        "id": "bedtime",
        "label": "Bedtime in 10m",
        "icon": "🌙",
        "message": "Bedtime in ten minutes. Time to wrap up and brush your teeth!",
    },
    {
        "id": "downstairs",
        "label": "Come Downstairs",
        "icon": "👋",
        "message": "Could you come downstairs for a moment, please?",
    },
    {
        "id": "homework",
        "label": "Homework Check",
        "icon": "📚",
        "message": "Quick homework check-in! Let us know if you need any help.",
    },
    {
        "id": "screentime",
        "label": "5m Screen Warning",
        "icon": "🎮",
        "message": "Five-minute warning on screen time! Please find a good stopping point.",
    },
]

DEFAULT_KID_REPLIES: Final[list[dict[str, str]]] = [
    {
        "id": "omw",
        "label": "On my way!",
        "icon": "🏃",
        "message": "On my way!",
    },
    {
        "id": "ok",
        "label": "Okay, got it!",
        "icon": "👍",
        "message": "Okay, got it!",
    },
    {
        "id": "two_min",
        "label": "Give me 2 mins",
        "icon": "⏳",
        "message": "Almost done, give me two minutes!",
    },
    {
        "id": "help",
        "label": "Come to my room?",
        "icon": "🙋",
        "message": "Could you come to my room for a second?",
    },
]
