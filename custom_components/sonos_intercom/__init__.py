"""The Sonos Intercom custom integration for Home Assistant."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.components.frontend import add_extra_js_url, remove_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .audio_store import (
    AudioClipStore,
    SonosIntercomChimeStreamView,
    SonosIntercomClipStreamView,
    SonosIntercomUploadView,
)
from .const import (
    CARD_SCRIPT_URL,
    CHIME_STYLES,
    DOMAIN,
    PLAYBACK_MODES,
    SERVICE_ANNOUNCE,
    SERVICE_KID_REPLY,
    SERVICE_PLAY_CLIP,
    STATIC_URL_BASE,
)
from .intercom import SonosIntercomController

PLATFORMS: list[Platform] = [
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SENSOR,
]

STATIC_DIR = Path(__file__).parent / "www"
DATA_HTTP_REGISTERED = "_http_registered"
DATA_AUDIO_STORE = "_audio_store"

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

ANNOUNCE_SCHEMA = vol.Schema(
    {
        vol.Required("message"): cv.string,
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional("targets"): vol.Any(cv.entity_ids, cv.string),
        vol.Optional("volume"): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
        vol.Optional("chime_style"): vol.In(CHIME_STYLES),
        vol.Optional("tts_entity"): cv.string,
        vol.Optional("language"): cv.string,
        vol.Optional("playback_mode"): vol.In(PLAYBACK_MODES),
        vol.Optional("sender"): cv.string,
    }
)

PLAY_CLIP_SCHEMA = vol.Schema(
    {
        vol.Optional("clip_token"): cv.string,
        vol.Optional("media_url"): cv.string,
        vol.Optional(ATTR_ENTITY_ID): cv.entity_ids,
        vol.Optional("targets"): vol.Any(cv.entity_ids, cv.string),
        vol.Optional("volume"): vol.All(vol.Coerce(int), vol.Range(min=1, max=100)),
        vol.Optional("chime_style"): vol.In(CHIME_STYLES),
        vol.Optional("playback_mode"): vol.In(PLAYBACK_MODES),
        vol.Optional("sender"): cv.string,
    }
)

KID_REPLY_SCHEMA = vol.Schema(
    {
        vol.Required("room"): cv.string,
        vol.Required("message"): cv.string,
        vol.Optional("announce_on_parent_speakers"): cv.boolean,
    }
)


def _get_active_controller(hass: HomeAssistant) -> SonosIntercomController:
    """Return the loaded SonosIntercomController or raise ServiceValidationError."""
    domain_data: dict[str, Any] = hass.data.get(DOMAIN, {})
    for key, val in domain_data.items():
        if not key.startswith("_") and isinstance(val, SonosIntercomController):
            return val
    raise ServiceValidationError("Sonos Intercom integration is not loaded.")


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/get_state",
    }
)
@websocket_api.async_response
async def websocket_get_state(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Return live Sonos Intercom configuration, presets, and recent activity."""
    try:
        controller = _get_active_controller(hass)
    except ServiceValidationError as err:
        connection.send_error(msg["id"], "not_loaded", str(err))
        return

    connection.send_result(msg["id"], controller.as_frontend_dict())


def _register_services(hass: HomeAssistant) -> None:
    """Register Sonos Intercom actions once."""
    if hass.services.has_service(DOMAIN, SERVICE_ANNOUNCE):
        return

    async def _handle_announce(call: ServiceCall) -> None:
        controller = _get_active_controller(hass)
        targets = call.data.get("targets") or call.data.get(ATTR_ENTITY_ID)
        await controller.async_announce_tts(
            message=call.data["message"],
            targets=targets,
            volume=call.data.get("volume"),
            chime_style=call.data.get("chime_style"),
            tts_entity=call.data.get("tts_entity"),
            language=call.data.get("language"),
            playback_mode=call.data.get("playback_mode"),
            sender=call.data.get("sender", "Parent Intercom"),
        )

    async def _handle_play_clip(call: ServiceCall) -> None:
        controller = _get_active_controller(hass)
        targets = call.data.get("targets") or call.data.get(ATTR_ENTITY_ID)
        await controller.async_play_clip(
            clip_token=call.data.get("clip_token"),
            media_url=call.data.get("media_url"),
            targets=targets,
            volume=call.data.get("volume"),
            chime_style=call.data.get("chime_style"),
            playback_mode=call.data.get("playback_mode"),
            sender=call.data.get("sender", "Voice Intercom"),
        )

    async def _handle_kid_reply(call: ServiceCall) -> None:
        controller = _get_active_controller(hass)
        await controller.async_kid_reply(
            room=call.data["room"],
            message=call.data["message"],
            announce_on_parent_speakers=call.data.get("announce_on_parent_speakers"),
        )

    hass.services.async_register(
        DOMAIN, SERVICE_ANNOUNCE, _handle_announce, schema=ANNOUNCE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_PLAY_CLIP, _handle_play_clip, schema=PLAY_CLIP_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_KID_REPLY, _handle_kid_reply, schema=KID_REPLY_SCHEMA
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register static Lovelace bundle, HTTP audio endpoints, and actions."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if not domain_data.get(DATA_HTTP_REGISTERED):
        audio_store = AudioClipStore()
        domain_data[DATA_AUDIO_STORE] = audio_store

        if STATIC_DIR.is_dir():
            await hass.http.async_register_static_paths(
                [StaticPathConfig(STATIC_URL_BASE, str(STATIC_DIR), False)]
            )

        hass.http.register_view(SonosIntercomUploadView(audio_store))
        hass.http.register_view(SonosIntercomClipStreamView(audio_store))
        hass.http.register_view(SonosIntercomChimeStreamView(audio_store))
        websocket_api.async_register_command(hass, websocket_get_state)
        domain_data[DATA_HTTP_REGISTERED] = True

    _register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Sonos Intercom from a config entry."""
    if DOMAIN not in hass.data or not hass.data[DOMAIN].get(DATA_HTTP_REGISTERED):
        await async_setup(hass, {})

    audio_store: AudioClipStore = hass.data[DOMAIN][DATA_AUDIO_STORE]
    controller = SonosIntercomController(hass, entry, audio_store)
    hass.data[DOMAIN][entry.entry_id] = controller

    add_extra_js_url(hass, CARD_SCRIPT_URL)

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload_entry))
    return True


async def _async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry when options change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a Sonos Intercom config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id, None)
        if not any(
            other.state is ConfigEntryState.LOADED
            for other in hass.config_entries.async_entries(DOMAIN)
            if other.entry_id != entry.entry_id
        ):
            remove_extra_js_url(hass, CARD_SCRIPT_URL)
            for svc in (SERVICE_ANNOUNCE, SERVICE_PLAY_CLIP, SERVICE_KID_REPLY):
                if hass.services.has_service(DOMAIN, svc):
                    hass.services.async_remove(DOMAIN, svc)

    return unload_ok
