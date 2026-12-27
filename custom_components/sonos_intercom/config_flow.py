"""Config flow and options flow for the Sonos Intercom integration."""

from __future__ import annotations

import json
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CHIME_DINNER_BELL,
    CHIME_DOORBELL,
    CHIME_GENTLE,
    CHIME_NONE,
    CONF_ANNOUNCE_REPLIES_ON_SPEAKERS,
    CONF_CHIME_STYLE,
    CONF_DEFAULT_VOLUME,
    CONF_KID_REPLIES_JSON,
    CONF_KID_SPEAKERS,
    CONF_MAX_VOLUME,
    CONF_NOTIFY_TARGETS,
    CONF_PARENT_SPEAKERS,
    CONF_PLAYBACK_MODE,
    CONF_PRESETS_JSON,
    CONF_TTS_ENTITY,
    CONF_TTS_LANGUAGE,
    DEFAULT_ANNOUNCE_REPLIES,
    DEFAULT_CHIME_STYLE,
    DEFAULT_FAMILY_PRESETS,
    DEFAULT_KID_REPLIES,
    DEFAULT_MAX_VOLUME,
    DEFAULT_PLAYBACK_MODE,
    DEFAULT_VOLUME,
    DOMAIN,
    NAME,
    PLAYBACK_MODE_ANNOUNCE,
    PLAYBACK_MODE_SNAPSHOT,
)


def _validate_presets_json(raw: str) -> bool:
    """Validate optional custom presets JSON list."""
    stripped = raw.strip()
    if not stripped:
        return True
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return False
    if not isinstance(parsed, list):
        return False
    return all(
        isinstance(item, dict) and str(item.get("message", "")).strip()
        for item in parsed
    )


def _build_main_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Build the UI schema shared by initial setup and options reconfiguration."""
    notify_default = defaults.get(CONF_NOTIFY_TARGETS, "")
    if isinstance(notify_default, list):
        notify_default = ", ".join(notify_default)

    presets_default = defaults.get(CONF_PRESETS_JSON)
    if presets_default is None:
        presets_default = json.dumps(DEFAULT_FAMILY_PRESETS, ensure_ascii=False, indent=2)

    replies_default = defaults.get(CONF_KID_REPLIES_JSON)
    if replies_default is None:
        replies_default = json.dumps(DEFAULT_KID_REPLIES, ensure_ascii=False, indent=2)

    fields: dict[Any, Any] = {
        vol.Optional(
            CONF_KID_SPEAKERS,
            default=defaults.get(CONF_KID_SPEAKERS, []),
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="media_player",
                multiple=True,
            )
        ),
        vol.Optional(
            CONF_PARENT_SPEAKERS,
            default=defaults.get(CONF_PARENT_SPEAKERS, []),
        ): selector.EntitySelector(
            selector.EntitySelectorConfig(
                domain="media_player",
                multiple=True,
            )
        ),
    }

    tts_default = defaults.get(CONF_TTS_ENTITY)
    if tts_default:
        fields[vol.Optional(CONF_TTS_ENTITY, default=tts_default)] = (
            selector.EntitySelector(
                selector.EntitySelectorConfig(domain="tts", multiple=False)
            )
        )
    else:
        fields[vol.Optional(CONF_TTS_ENTITY)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="tts", multiple=False)
        )

    fields.update(
        {
            vol.Optional(
                CONF_TTS_LANGUAGE,
                default=defaults.get(CONF_TTS_LANGUAGE, ""),
            ): selector.TextSelector(),
            vol.Optional(
                CONF_DEFAULT_VOLUME,
                default=int(defaults.get(CONF_DEFAULT_VOLUME, DEFAULT_VOLUME)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=1,
                    max=100,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Optional(
                CONF_MAX_VOLUME,
                default=int(defaults.get(CONF_MAX_VOLUME, DEFAULT_MAX_VOLUME)),
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=10,
                    max=100,
                    step=1,
                    unit_of_measurement="%",
                    mode=selector.NumberSelectorMode.SLIDER,
                )
            ),
            vol.Optional(
                CONF_PLAYBACK_MODE,
                default=defaults.get(CONF_PLAYBACK_MODE, DEFAULT_PLAYBACK_MODE),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(
                            value=PLAYBACK_MODE_ANNOUNCE,
                            label="Smart Audio Ducking Overlay (Sonos S2 Announce)",
                        ),
                        selector.SelectOptionDict(
                            value=PLAYBACK_MODE_SNAPSHOT,
                            label="Snapshot & Restore (Legacy Sonos S1 / Multi-room Group)",
                        ),
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(
                CONF_CHIME_STYLE,
                default=defaults.get(CONF_CHIME_STYLE, DEFAULT_CHIME_STYLE),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(
                            value=CHIME_GENTLE, label="Gentle Two-Note Chime"
                        ),
                        selector.SelectOptionDict(
                            value=CHIME_DOORBELL, label="Classic Ding-Dong"
                        ),
                        selector.SelectOptionDict(
                            value=CHIME_DINNER_BELL, label="Rising Dinner Triad"
                        ),
                        selector.SelectOptionDict(value=CHIME_NONE, label="No Chime"),
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
            vol.Optional(
                CONF_NOTIFY_TARGETS,
                default=notify_default,
            ): selector.TextSelector(),
            vol.Optional(
                CONF_ANNOUNCE_REPLIES_ON_SPEAKERS,
                default=bool(
                    defaults.get(
                        CONF_ANNOUNCE_REPLIES_ON_SPEAKERS, DEFAULT_ANNOUNCE_REPLIES
                    )
                ),
            ): selector.BooleanSelector(),
            vol.Optional(
                CONF_PRESETS_JSON,
                default=presets_default,
            ): selector.TextSelector(
                selector.TextSelectorConfig(multiline=True)
            ),
            vol.Optional(
                CONF_KID_REPLIES_JSON,
                default=replies_default,
            ): selector.TextSelector(
                selector.TextSelectorConfig(multiline=True)
            ),
        }
    )

    return vol.Schema(fields)


def _normalize_user_input(
    user_input: dict[str, Any], errors: dict[str, str]
) -> dict[str, Any]:
    """Validate and normalize form input."""
    max_vol = int(round(user_input.get(CONF_MAX_VOLUME, DEFAULT_MAX_VOLUME)))
    def_vol = int(round(user_input.get(CONF_DEFAULT_VOLUME, DEFAULT_VOLUME)))
    if def_vol > max_vol:
        def_vol = max_vol

    presets_raw = str(user_input.get(CONF_PRESETS_JSON, "") or "")
    if not _validate_presets_json(presets_raw):
        errors[CONF_PRESETS_JSON] = "invalid_presets_json"

    replies_raw = str(user_input.get(CONF_KID_REPLIES_JSON, "") or "")
    if not _validate_presets_json(replies_raw):
        errors[CONF_KID_REPLIES_JSON] = "invalid_presets_json"

    raw_notify = str(user_input.get(CONF_NOTIFY_TARGETS, "") or "")
    notify_list = [part.strip() for part in raw_notify.split(",") if part.strip()]

    return {
        CONF_KID_SPEAKERS: list(user_input.get(CONF_KID_SPEAKERS, [])),
        CONF_PARENT_SPEAKERS: list(user_input.get(CONF_PARENT_SPEAKERS, [])),
        CONF_TTS_ENTITY: str(user_input.get(CONF_TTS_ENTITY, "") or "").strip(),
        CONF_TTS_LANGUAGE: str(user_input.get(CONF_TTS_LANGUAGE, "") or "").strip(),
        CONF_DEFAULT_VOLUME: def_vol,
        CONF_MAX_VOLUME: max_vol,
        CONF_PLAYBACK_MODE: user_input.get(CONF_PLAYBACK_MODE, DEFAULT_PLAYBACK_MODE),
        CONF_CHIME_STYLE: user_input.get(CONF_CHIME_STYLE, DEFAULT_CHIME_STYLE),
        CONF_NOTIFY_TARGETS: notify_list,
        CONF_ANNOUNCE_REPLIES_ON_SPEAKERS: bool(
            user_input.get(CONF_ANNOUNCE_REPLIES_ON_SPEAKERS, DEFAULT_ANNOUNCE_REPLIES)
        ),
        CONF_PRESETS_JSON: presets_raw.strip(),
        CONF_KID_REPLIES_JSON: replies_raw.strip(),
    }


class SonosIntercomConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Sonos Intercom."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> SonosIntercomOptionsFlow:
        """Return the options flow handler."""
        return SonosIntercomOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the initial setup step."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()

        errors: dict[str, str] = {}
        if user_input is not None:
            cleaned = _normalize_user_input(user_input, errors)
            if not errors:
                return self.async_create_entry(title=NAME, data=cleaned)

        return self.async_show_form(
            step_id="user",
            data_schema=_build_main_schema(user_input or {}),
            errors=errors,
        )


class SonosIntercomOptionsFlow(OptionsFlow):
    """Handle Sonos Intercom options updates."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage Sonos Intercom options."""
        current = {**self.config_entry.data, **self.config_entry.options}
        errors: dict[str, str] = {}

        if user_input is not None:
            cleaned = _normalize_user_input(user_input, errors)
            if not errors:
                return self.async_create_entry(title="", data=cleaned)

        return self.async_show_form(
            step_id="init",
            data_schema=_build_main_schema(user_input or current),
            errors=errors,
        )
