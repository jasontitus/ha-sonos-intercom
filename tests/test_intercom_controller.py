"""Unit tests for SonosIntercomController, playback modes, volume caps, and kid replies."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import io
import struct
from typing import Any
import wave

import pytest

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ServiceValidationError

from custom_components.sonos_intercom.audio_store import AudioClipStore
from custom_components.sonos_intercom.config_flow import SonosIntercomConfigFlow
from custom_components.sonos_intercom.const import (
    CHIME_GENTLE,
    CHIME_NONE,
    CONF_ANNOUNCE_REPLIES_ON_SPEAKERS,
    CONF_CHIME_STYLE,
    CONF_DEFAULT_VOLUME,
    CONF_KID_SPEAKERS,
    CONF_MAX_VOLUME,
    CONF_NOTIFY_TARGETS,
    CONF_PARENT_SPEAKERS,
    CONF_PLAYBACK_MODE,
    CONF_PRESETS_JSON,
    CONF_TTS_ENTITY,
    EVENT_INTERCOM,
    PLAYBACK_MODE_ANNOUNCE,
    PLAYBACK_MODE_SNAPSHOT,
)
from custom_components.sonos_intercom.intercom import SonosIntercomController


class _FakeServices:
    def __init__(self, registered: set[tuple[str, str]] | None = None) -> None:
        self.calls: list[dict[str, Any]] = []
        self._registered = registered or {
            ("sonos", "snapshot"),
            ("sonos", "restore"),
            ("notify", "mobile_app_parent_phone"),
        }

    def has_service(self, domain: str, service: str) -> bool:
        return (domain, service) in self._registered

    async def async_call(
        self,
        domain: str,
        service: str,
        service_data: dict[str, Any] | None = None,
        blocking: bool = False,
        target: dict[str, Any] | None = None,
    ) -> None:
        self.calls.append(
            {
                "domain": domain,
                "service": service,
                "data": dict(service_data or {}),
                "target": target,
                "blocking": blocking,
            }
        )


class _FakeBus:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict[str, Any]]] = []

    def async_fire(self, event_type: str, event_data: dict[str, Any]) -> None:
        self.events.append((event_type, event_data))


@dataclass
class _FakeHass:
    services: _FakeServices = field(default_factory=_FakeServices)
    bus: _FakeBus = field(default_factory=_FakeBus)
    states: dict[str, Any] = field(default_factory=dict)
    persistent_notifications: list[dict[str, str]] = field(default_factory=list)
    _test_base_url: str = "http://192.168.1.50:8123"

    async def async_add_executor_job(self, func: Any, *args: Any) -> Any:
        return func(*args)


def _make_tiny_wav() -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(24000)
        wf.writeframes(struct.pack("<1000h", *([4000] * 1000)))
    return out.getvalue()


def test_announce_tts_overlay_ducking_and_safety_volume_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Sonos S2 announce overlay mode clamps volume to max_volume and ducks audio."""
    # Patch asyncio.sleep so chime pause completes instantaneously in unit tests
    async def _fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", _fast_sleep)

    hass = _FakeHass()
    entry = ConfigEntry(
        entry_id="entry_1",
        data={
            CONF_KID_SPEAKERS: ["media_player.emmas_room", "media_player.leos_room"],
            CONF_PARENT_SPEAKERS: ["media_player.kitchen"],
            CONF_TTS_ENTITY: "tts.piper",
            CONF_DEFAULT_VOLUME: 40,
            CONF_MAX_VOLUME: 65,
            CONF_PLAYBACK_MODE: PLAYBACK_MODE_ANNOUNCE,
            CONF_CHIME_STYLE: CHIME_GENTLE,
        },
    )
    controller = SonosIntercomController(hass, entry, AudioClipStore())

    # Requesting volume=95 must be clamped to safety max_volume=65
    record = asyncio.run(
        controller.async_announce_tts(
            message="Dinner is ready!",
            volume=95,
        )
    )

    assert record["volume"] == 65
    assert record["targets"] == ["media_player.emmas_room", "media_player.leos_room"]

    play_calls = [
        c for c in hass.services.calls if c["domain"] == "media_player" and c["service"] == "play_media"
    ]
    assert len(play_calls) == 2  # Chime overlay + TTS overlay
    assert play_calls[0]["data"]["announce"] is True
    assert play_calls[0]["data"]["extra"] == {"volume": 65}
    assert "/api/sonos_intercom/chimes/gentle.wav" in play_calls[0]["data"]["media_content_id"]

    assert play_calls[1]["data"]["announce"] is True
    assert play_calls[1]["data"]["extra"] == {"volume": 65}
    assert "media-source://tts/tts.piper" in play_calls[1]["data"]["media_content_id"]

    assert hass.bus.events[-1][0] == EVENT_INTERCOM


def test_snapshot_restore_mode_with_push_to_talk_clip(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify legacy Sonos snapshot -> volume_set -> play_media -> restore lifecycle."""
    async def _fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", _fast_sleep)

    hass = _FakeHass()
    store = AudioClipStore()
    clip = store.store_voice_upload(_make_tiny_wav(), chime_style=CHIME_GENTLE)

    entry = ConfigEntry(
        entry_id="entry_2",
        data={
            CONF_KID_SPEAKERS: ["media_player.playroom"],
            CONF_DEFAULT_VOLUME: 50,
            CONF_MAX_VOLUME: 80,
            CONF_PLAYBACK_MODE: PLAYBACK_MODE_SNAPSHOT,
            CONF_CHIME_STYLE: CHIME_NONE,
        },
    )
    controller = SonosIntercomController(hass, entry, store)

    asyncio.run(controller.async_play_clip(clip_token=clip.token))

    ordered_services = [(c["domain"], c["service"]) for c in hass.services.calls]
    assert ordered_services == [
        ("sonos", "snapshot"),
        ("media_player", "volume_set"),
        ("media_player", "play_media"),
        ("sonos", "restore"),
    ]


def test_kid_reply_notifies_parents_and_speaks_on_parent_speaker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify kid quick-reply pushes mobile notification and optionally speaks in kitchen."""
    async def _fast_sleep(_delay: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", _fast_sleep)

    hass = _FakeHass()
    entry = ConfigEntry(
        entry_id="entry_3",
        data={
            CONF_KID_SPEAKERS: ["media_player.emmas_room"],
            CONF_PARENT_SPEAKERS: ["media_player.kitchen"],
            CONF_NOTIFY_TARGETS: ["notify.mobile_app_parent_phone"],
            CONF_ANNOUNCE_REPLIES_ON_SPEAKERS: True,
            CONF_CHIME_STYLE: CHIME_NONE,
        },
    )
    controller = SonosIntercomController(hass, entry, AudioClipStore())

    reply = asyncio.run(
        controller.async_kid_reply(room="Emma's Room", message="On my way!")
    )

    assert reply["room"] == "Emma's Room"
    assert controller.last_reply == reply

    notify_calls = [c for c in hass.services.calls if c["domain"] == "notify"]
    assert len(notify_calls) == 1
    assert notify_calls[0]["service"] == "mobile_app_parent_phone"
    assert notify_calls[0]["data"]["message"] == "On my way!"

    # Also announced on parent kitchen Sonos
    kitchen_plays = [
        c
        for c in hass.services.calls
        if c["domain"] == "media_player"
        and c["data"].get("entity_id") == ["media_player.kitchen"]
    ]
    assert len(kitchen_plays) == 1


def test_empty_message_or_missing_targets_raises_validation_error() -> None:
    """Verify empty message or missing speakers raises ServiceValidationError."""
    hass = _FakeHass()
    entry = ConfigEntry(entry_id="entry_4", data={CONF_KID_SPEAKERS: []})
    controller = SonosIntercomController(hass, entry, AudioClipStore())

    with pytest.raises(ServiceValidationError):
        asyncio.run(controller.async_announce_tts(message="   "))

    with pytest.raises(ServiceValidationError):
        asyncio.run(controller.async_announce_tts(message="Hello!"))


def test_config_flow_validation() -> None:
    """Verify ConfigFlow rejects invalid presets JSON and clamps default_volume <= max_volume."""
    flow = SonosIntercomConfigFlow()

    bad = asyncio.run(
        flow.async_step_user({CONF_PRESETS_JSON: "{not-a-json-list}"})
    )
    assert bad["type"] == "form"
    assert bad["errors"][CONF_PRESETS_JSON] == "invalid_presets_json"

    good = asyncio.run(
        flow.async_step_user(
            {
                CONF_KID_SPEAKERS: ["media_player.emmas_room"],
                CONF_DEFAULT_VOLUME: 85,
                CONF_MAX_VOLUME: 60,
                CONF_PRESETS_JSON: '[{"label":"Dinner","message":"Come eat!"}]',
            }
        )
    )
    assert good["type"] == "create_entry"
    assert good["data"][CONF_DEFAULT_VOLUME] == 60
