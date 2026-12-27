"""Core intercom coordinator and Sonos playback orchestration."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable
import json
import logging
from typing import Any

from homeassistant.components import persistent_notification, tts
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.util import dt as dt_util

from .audio_store import AudioClipStore
from .chime import build_announcement_wav
from .const import (
    CHIME_GENTLE,
    CHIME_NONE,
    CHIME_STYLES,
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
    EVENT_INTERCOM,
    MAX_HISTORY_ITEMS,
    NAME,
    PLAYBACK_MODE_ANNOUNCE,
    PLAYBACK_MODE_SNAPSHOT,
    VERSION,
)

_LOGGER = logging.getLogger(__name__)


def parse_presets_json(
    raw_json: str | None, fallback: list[dict[str, str]]
) -> list[dict[str, str]]:
    """Parse customizable preset buttons from JSON option string with safe fallback."""
    if not raw_json or not raw_json.strip():
        return list(fallback)
    try:
        parsed = json.loads(raw_json)
    except ValueError:
        return list(fallback)
    if not isinstance(parsed, list):
        return list(fallback)

    valid: list[dict[str, str]] = []
    for idx, item in enumerate(parsed):
        if not isinstance(item, dict):
            continue
        message = str(item.get("message", "")).strip()
        label = str(item.get("label", "")).strip() or message[:28]
        if not message:
            continue
        valid.append(
            {
                "id": str(item.get("id") or f"preset_{idx}"),
                "label": label,
                "icon": str(item.get("icon") or "📢"),
                "message": message,
            }
        )
    return valid or list(fallback)


class SonosIntercomController:
    """Manage Sonos intercom announcements, voice clips, and kid quick-replies."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        audio_store: AudioClipStore,
    ) -> None:
        """Initialize the controller."""
        self.hass = hass
        self.entry = entry
        self.audio_store = audio_store
        self._listeners: list[Callable[[], None]] = []

        cfg = self.merged_config
        self._default_volume: int = int(cfg.get(CONF_DEFAULT_VOLUME, DEFAULT_VOLUME))
        self._chime_style: str = str(cfg.get(CONF_CHIME_STYLE, DEFAULT_CHIME_STYLE))
        if self._chime_style not in CHIME_STYLES:
            self._chime_style = DEFAULT_CHIME_STYLE

        self.last_announcement: dict[str, Any] | None = None
        self.last_reply: dict[str, Any] | None = None
        self.history: deque[dict[str, Any]] = deque(maxlen=MAX_HISTORY_ITEMS)

    @property
    def merged_config(self) -> dict[str, Any]:
        """Return merged entry data and options."""
        return {**self.entry.data, **self.entry.options}

    @property
    def device_info(self) -> DeviceInfo:
        """Return device registry metadata for Sonos Intercom entities."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.entry.entry_id)},
            name=NAME,
            manufacturer="Home Assistant Community",
            model="Sonos Family Intercom",
            sw_version=VERSION,
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def kid_speakers(self) -> list[str]:
        """Return configured kids' room Sonos media_player entity IDs."""
        return list(self.merged_config.get(CONF_KID_SPEAKERS, []))

    @property
    def parent_speakers(self) -> list[str]:
        """Return configured parent Sonos media_player entity IDs."""
        return list(self.merged_config.get(CONF_PARENT_SPEAKERS, []))

    @property
    def notify_targets(self) -> list[str]:
        """Return configured notify service names for kid replies."""
        raw = self.merged_config.get(CONF_NOTIFY_TARGETS, [])
        if isinstance(raw, str):
            return [part.strip() for part in raw.split(",") if part.strip()]
        return [str(item).strip() for item in raw if str(item).strip()]

    @property
    def max_volume(self) -> int:
        """Return configured safety volume cap (1-100)."""
        return max(1, min(100, int(self.merged_config.get(CONF_MAX_VOLUME, DEFAULT_MAX_VOLUME))))

    @property
    def default_volume(self) -> int:
        """Return active default announcement volume clamped to max_volume."""
        return max(1, min(self.max_volume, self._default_volume))

    def set_default_volume(self, volume: int) -> None:
        """Update active default volume and notify entity listeners."""
        self._default_volume = max(1, min(self.max_volume, int(round(volume))))
        self._notify_listeners()

    @property
    def chime_style(self) -> str:
        """Return active pre-announcement chime style."""
        return self._chime_style

    def set_chime_style(self, style: str) -> None:
        """Update active chime style and notify entity listeners."""
        if style not in CHIME_STYLES:
            raise ServiceValidationError(f"Unsupported chime style: {style}")
        self._chime_style = style
        self._notify_listeners()

    @property
    def playback_mode(self) -> str:
        """Return active Sonos playback mode."""
        mode = str(self.merged_config.get(CONF_PLAYBACK_MODE, DEFAULT_PLAYBACK_MODE))
        if mode not in (PLAYBACK_MODE_ANNOUNCE, PLAYBACK_MODE_SNAPSHOT):
            return PLAYBACK_MODE_ANNOUNCE
        return mode

    @property
    def tts_entity(self) -> str | None:
        """Return configured TTS entity ID (or None to auto-resolve HA default)."""
        val = str(self.merged_config.get(CONF_TTS_ENTITY, "") or "").strip()
        return val or None

    @property
    def tts_language(self) -> str | None:
        """Return optional TTS language override."""
        val = str(self.merged_config.get(CONF_TTS_LANGUAGE, "") or "").strip()
        return val or None

    @property
    def announce_replies_on_speakers(self) -> bool:
        """Return whether kid replies should also be spoken on parent speakers."""
        return bool(
            self.merged_config.get(
                CONF_ANNOUNCE_REPLIES_ON_SPEAKERS, DEFAULT_ANNOUNCE_REPLIES
            )
        )

    @property
    def presets(self) -> list[dict[str, str]]:
        """Return configured one-tap family announcement presets."""
        return parse_presets_json(
            self.merged_config.get(CONF_PRESETS_JSON), DEFAULT_FAMILY_PRESETS
        )

    @property
    def kid_replies(self) -> list[dict[str, str]]:
        """Return configured kid quick-reply buttons."""
        return parse_presets_json(
            self.merged_config.get(CONF_KID_REPLIES_JSON), DEFAULT_KID_REPLIES
        )

    @callback
    def async_add_listener(self, update_callback: Callable[[], None]) -> Callable[[], None]:
        """Subscribe an entity to controller state updates."""
        self._listeners.append(update_callback)

        @callback
        def _remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return _remove

    @callback
    def _notify_listeners(self) -> None:
        """Notify all subscribed entities."""
        for listener in list(self._listeners):
            listener()

    def _resolve_targets(self, targets: list[str] | str | None) -> list[str]:
        """Resolve target speaker entity IDs or fall back to configured kid_speakers."""
        if isinstance(targets, str):
            resolved = [t.strip() for t in targets.split(",") if t.strip()]
        elif isinstance(targets, list):
            resolved = [str(t).strip() for t in targets if str(t).strip()]
        else:
            resolved = []

        if not resolved:
            resolved = self.kid_speakers

        if not resolved:
            raise ServiceValidationError(
                "No target Sonos speakers specified and no default kids' room speakers configured."
            )
        return resolved

    def _clamp_volume(self, volume: int | None) -> int:
        """Clamp requested volume percentage to [1, max_volume]."""
        requested = self.default_volume if volume is None else int(round(volume))
        return max(1, min(self.max_volume, requested))

    def _build_local_url(self, relative_path: str) -> str:
        """Resolve Home Assistant's internal LAN URL so Sonos speakers can stream audio."""
        try:
            base = get_url(self.hass, prefer_external=False, allow_ip=True)
        except NoURLAvailableError:
            try:
                base = get_url(self.hass, prefer_external=True)
            except NoURLAvailableError:
                base = "http://127.0.0.1:8123"
        return f"{base.rstrip('/')}{relative_path}"

    async def _async_play_on_sonos(
        self,
        *,
        targets: list[str],
        media_content_id: str,
        media_content_type: str,
        volume: int,
        playback_mode: str,
        estimated_duration: float,
        pre_chime_style: str = CHIME_NONE,
    ) -> None:
        """Play an audio stream on target Sonos speakers using overlay ducking or snapshot/restore."""
        if playback_mode == PLAYBACK_MODE_SNAPSHOT:
            has_sonos_snapshot = self.hass.services.has_service("sonos", "snapshot") and (
                self.hass.services.has_service("sonos", "restore")
            )
            if has_sonos_snapshot:
                await self.hass.services.async_call(
                    "sonos",
                    "snapshot",
                    {"entity_id": targets, "with_group": True},
                    blocking=True,
                )
            try:
                await self.hass.services.async_call(
                    "media_player",
                    "volume_set",
                    {"entity_id": targets, "volume_level": round(volume / 100.0, 3)},
                    blocking=True,
                )
                if pre_chime_style != CHIME_NONE:
                    _, chime_dur = await self.hass.async_add_executor_job(
                        self.audio_store.get_chime, pre_chime_style
                    )
                    chime_url = self._build_local_url(
                        f"/api/{DOMAIN}/chimes/{pre_chime_style}.wav"
                    )
                    await self.hass.services.async_call(
                        "media_player",
                        "play_media",
                        {
                            "entity_id": targets,
                            "media_content_id": chime_url,
                            "media_content_type": "music",
                        },
                        blocking=True,
                    )
                    await asyncio.sleep(chime_dur + 0.25)

                await self.hass.services.async_call(
                    "media_player",
                    "play_media",
                    {
                        "entity_id": targets,
                        "media_content_id": media_content_id,
                        "media_content_type": media_content_type,
                    },
                    blocking=True,
                )
                await asyncio.sleep(max(1.5, estimated_duration + 1.2))
            finally:
                if has_sonos_snapshot:
                    await self.hass.services.async_call(
                        "sonos",
                        "restore",
                        {"entity_id": targets, "with_group": True},
                        blocking=True,
                    )
            return

        # Default: Sonos S2 native `announce: True` overlay with `extra.volume` audio ducking
        if pre_chime_style != CHIME_NONE:
            _, chime_dur = await self.hass.async_add_executor_job(
                self.audio_store.get_chime, pre_chime_style
            )
            chime_url = self._build_local_url(
                f"/api/{DOMAIN}/chimes/{pre_chime_style}.wav"
            )
            await self.hass.services.async_call(
                "media_player",
                "play_media",
                {
                    "entity_id": targets,
                    "media_content_id": chime_url,
                    "media_content_type": "music",
                    "announce": True,
                    "extra": {"volume": volume},
                },
                blocking=True,
            )
            await asyncio.sleep(chime_dur + 0.3)

        await self.hass.services.async_call(
            "media_player",
            "play_media",
            {
                "entity_id": targets,
                "media_content_id": media_content_id,
                "media_content_type": media_content_type,
                "announce": True,
                "extra": {"volume": volume},
            },
            blocking=True,
        )

    async def _async_try_stitch_tts_with_chime(
        self,
        media_source_id: str,
        chime_style: str,
    ) -> tuple[str, float] | None:
        """Attempt to render TTS WAV and stitch with chime into a single seamless stream."""
        get_audio = getattr(tts, "async_get_media_source_audio", None)
        if get_audio is None:
            return None
        try:
            ext, audio_bytes = await get_audio(self.hass, media_source_id)
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Skipping single-stream WAV TTS stitch: %s", err)
            return None

        if str(ext).lower().lstrip(".") != "wav" or not audio_bytes:
            return None

        try:
            stitched_wav, duration = await self.hass.async_add_executor_job(
                build_announcement_wav,
                audio_bytes,
                chime_style,
                24000,
                False,
            )
        except ValueError as err:
            _LOGGER.debug("TTS WAV header incompatible with direct stitch: %s", err)
            return None

        clip = self.audio_store.store_wav(stitched_wav, duration)
        url = self._build_local_url(f"/api/{DOMAIN}/clips/{clip.token}.wav")
        return url, duration

    async def async_announce_tts(
        self,
        *,
        message: str,
        targets: list[str] | str | None = None,
        volume: int | None = None,
        chime_style: str | None = None,
        tts_entity: str | None = None,
        language: str | None = None,
        playback_mode: str | None = None,
        sender: str = "Parent Intercom",
    ) -> dict[str, Any]:
        """Broadcast a Text-to-Speech message to the selected Sonos rooms."""
        clean_message = message.strip()
        if not clean_message:
            raise ServiceValidationError("Intercom message cannot be empty.")

        resolved_targets = self._resolve_targets(targets)
        clamped_volume = self._clamp_volume(volume)
        active_chime = (
            chime_style if chime_style in CHIME_STYLES else self.chime_style
        )
        active_mode = (
            playback_mode
            if playback_mode in (PLAYBACK_MODE_ANNOUNCE, PLAYBACK_MODE_SNAPSHOT)
            else self.playback_mode
        )
        engine = tts_entity or self.tts_entity
        lang = language or self.tts_language
        est_speech_secs = max(2.2, len(clean_message.split()) * 0.44 + 1.1)

        # Support legacy `tts.*_say` service names if explicitly configured
        if (
            engine
            and engine.endswith("_say")
            and self.hass.states.get(engine) is None
            and self.hass.services.has_service("tts", engine.removeprefix("tts."))
        ):
            legacy_service = engine.removeprefix("tts.")
            if active_chime != CHIME_NONE:
                _, chime_dur = await self.hass.async_add_executor_job(
                    self.audio_store.get_chime, active_chime
                )
                chime_url = self._build_local_url(
                    f"/api/{DOMAIN}/chimes/{active_chime}.wav"
                )
                await self.hass.services.async_call(
                    "media_player",
                    "play_media",
                    {
                        "entity_id": resolved_targets,
                        "media_content_id": chime_url,
                        "media_content_type": "music",
                        "announce": active_mode == PLAYBACK_MODE_ANNOUNCE,
                        "extra": {"volume": clamped_volume},
                    },
                    blocking=True,
                )
                await asyncio.sleep(chime_dur + 0.3)

            payload: dict[str, Any] = {
                "entity_id": resolved_targets,
                "message": clean_message,
            }
            if lang:
                payload["language"] = lang
            await self.hass.services.async_call("tts", legacy_service, payload, blocking=True)
        else:
            try:
                media_source_id = tts.generate_media_source_id(
                    self.hass,
                    message=clean_message,
                    engine=engine,
                    language=lang,
                )
            except Exception as err:
                # Fallback to tts.speak action if media_source resolution fails
                if engine and self.hass.services.has_service("tts", "speak"):
                    _LOGGER.debug("Falling back to tts.speak for %s: %s", engine, err)
                    speak_data: dict[str, Any] = {
                        "media_player_entity_id": resolved_targets,
                        "message": clean_message,
                    }
                    if lang:
                        speak_data["language"] = lang
                    await self.hass.services.async_call(
                        "tts",
                        "speak",
                        speak_data,
                        target={"entity_id": engine},
                        blocking=True,
                    )
                else:
                    raise HomeAssistantError(
                        f"Unable to generate TTS audio (check your configured TTS engine): {err}"
                    ) from err
            else:
                stitched = await self._async_try_stitch_tts_with_chime(
                    media_source_id, active_chime
                )
                if stitched is not None:
                    stitched_url, stitched_dur = stitched
                    await self._async_play_on_sonos(
                        targets=resolved_targets,
                        media_content_id=stitched_url,
                        media_content_type="music",
                        volume=clamped_volume,
                        playback_mode=active_mode,
                        estimated_duration=stitched_dur,
                        pre_chime_style=CHIME_NONE,
                    )
                else:
                    await self._async_play_on_sonos(
                        targets=resolved_targets,
                        media_content_id=media_source_id,
                        media_content_type="provider",
                        volume=clamped_volume,
                        playback_mode=active_mode,
                        estimated_duration=est_speech_secs,
                        pre_chime_style=active_chime,
                    )

        record = {
            "type": "announcement",
            "mode": "tts",
            "message": clean_message,
            "targets": resolved_targets,
            "volume": clamped_volume,
            "chime": active_chime,
            "playback_mode": active_mode,
            "sender": sender,
            "timestamp": dt_util.utcnow().isoformat(),
        }
        self.last_announcement = record
        self.history.appendleft(record)
        self.hass.bus.async_fire(EVENT_INTERCOM, record)
        self._notify_listeners()
        return record

    async def async_play_clip(
        self,
        *,
        clip_token: str | None = None,
        media_url: str | None = None,
        targets: list[str] | str | None = None,
        volume: int | None = None,
        chime_style: str | None = None,
        playback_mode: str | None = None,
        sender: str = "Voice Intercom",
    ) -> dict[str, Any]:
        """Broadcast a recorded Push-to-Talk WAV clip or media URL to Sonos speakers."""
        resolved_targets = self._resolve_targets(targets)
        clamped_volume = self._clamp_volume(volume)
        active_mode = (
            playback_mode
            if playback_mode in (PLAYBACK_MODE_ANNOUNCE, PLAYBACK_MODE_SNAPSHOT)
            else self.playback_mode
        )

        if clip_token:
            clip = self.audio_store.get_clip(clip_token)
            if clip is None:
                raise HomeAssistantError(
                    "Voice clip token has expired or was not found. Please record again."
                )
            play_url = self._build_local_url(f"/api/{DOMAIN}/clips/{clip.token}.wav")
            duration = clip.duration
            # Chime was already stitched cleanly into uploaded voice clip
            pre_chime = CHIME_NONE
            label = f"Voice clip ({duration:.1f}s)"
        elif media_url and media_url.strip():
            play_url = media_url.strip()
            duration = 6.0
            pre_chime = (
                chime_style if chime_style in CHIME_STYLES else self.chime_style
            )
            label = "Audio clip"
        else:
            raise ServiceValidationError(
                "Either clip_token or media_url must be provided."
            )

        await self._async_play_on_sonos(
            targets=resolved_targets,
            media_content_id=play_url,
            media_content_type="music",
            volume=clamped_volume,
            playback_mode=active_mode,
            estimated_duration=duration,
            pre_chime_style=pre_chime,
        )

        record = {
            "type": "announcement",
            "mode": "voice",
            "message": label,
            "targets": resolved_targets,
            "volume": clamped_volume,
            "playback_mode": active_mode,
            "duration": round(duration, 2),
            "sender": sender,
            "timestamp": dt_util.utcnow().isoformat(),
        }
        self.last_announcement = record
        self.history.appendleft(record)
        self.hass.bus.async_fire(EVENT_INTERCOM, record)
        self._notify_listeners()
        return record

    async def async_kid_reply(
        self,
        *,
        room: str,
        message: str,
        announce_on_parent_speakers: bool | None = None,
    ) -> dict[str, Any]:
        """Handle a quick-reply acknowledgment from a kid's room."""
        clean_room = room.strip() or "Kids' Room"
        clean_msg = message.strip()
        if not clean_msg:
            raise ServiceValidationError("Reply message cannot be empty.")

        record = {
            "type": "kid_reply",
            "room": clean_room,
            "message": clean_msg,
            "timestamp": dt_util.utcnow().isoformat(),
        }
        self.last_reply = record
        self.history.appendleft(record)
        self.hass.bus.async_fire(EVENT_INTERCOM, record)
        self._notify_listeners()

        # Notify configured parent mobile app devices
        title = f"💬 Intercom Reply • {clean_room}"
        notified_any = False
        for target in self.notify_targets:
            service_name = target.removeprefix("notify.")
            if self.hass.services.has_service("notify", service_name):
                await self.hass.services.async_call(
                    "notify",
                    service_name,
                    {
                        "title": title,
                        "message": clean_msg,
                        "data": {
                            "tag": "sonos_intercom_kid_reply",
                            "group": "sonos-intercom",
                        },
                    },
                    blocking=False,
                )
                notified_any = True

        # Always show a persistent notification if no mobile notify services matched
        if not notified_any:
            persistent_notification.async_create(
                self.hass,
                message=f"**{clean_room}**: {clean_msg}",
                title="Sonos Intercom Reply",
                notification_id=f"{DOMAIN}_kid_reply",
            )

        should_speak = (
            self.announce_replies_on_speakers
            if announce_on_parent_speakers is None
            else announce_on_parent_speakers
        )
        if should_speak and self.parent_speakers:
            spoken = f"Reply from {clean_room}: {clean_msg}"
            try:
                await self.async_announce_tts(
                    message=spoken,
                    targets=self.parent_speakers,
                    sender=clean_room,
                )
            except HomeAssistantError as err:
                _LOGGER.warning(
                    "Failed to speak kid reply on parent Sonos speakers: %s", err
                )

        return record

    def as_frontend_dict(self) -> dict[str, Any]:
        """Serialize live configuration and recent history for the Lovelace card."""
        return {
            "kid_speakers": self.kid_speakers,
            "parent_speakers": self.parent_speakers,
            "default_volume": self.default_volume,
            "max_volume": self.max_volume,
            "chime_style": self.chime_style,
            "playback_mode": self.playback_mode,
            "tts_entity": self.tts_entity,
            "announce_replies_on_speakers": self.announce_replies_on_speakers,
            "presets": self.presets,
            "kid_replies": self.kid_replies,
            "last_announcement": self.last_announcement,
            "last_reply": self.last_reply,
            "history": list(self.history),
        }
