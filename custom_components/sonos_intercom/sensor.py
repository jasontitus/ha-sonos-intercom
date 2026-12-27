"""Sensor entities for Sonos Intercom status and kid replies."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .intercom import SonosIntercomController


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Sonos Intercom sensors from a config entry."""
    controller: SonosIntercomController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        [
            SonosIntercomLastMessageSensor(controller, entry),
            SonosIntercomLastReplySensor(controller, entry),
        ]
    )


class _BaseIntercomSensor(SensorEntity):
    """Base push-updated sensor subscribed to SonosIntercomController."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self, controller: SonosIntercomController, entry: ConfigEntry
    ) -> None:
        """Initialize base intercom sensor."""
        self._controller = controller
        self._entry = entry
        self._attr_device_info = controller.device_info

    async def async_added_to_hass(self) -> None:
        """Subscribe to controller updates."""
        self.async_on_remove(
            self._controller.async_add_listener(self.async_write_ha_state)
        )


class SonosIntercomLastMessageSensor(_BaseIntercomSensor):
    """Sensor showing the most recent intercom message sent."""

    _attr_translation_key = "last_message"
    _attr_icon = "mdi:bullhorn-variant-outline"

    def __init__(
        self, controller: SonosIntercomController, entry: ConfigEntry
    ) -> None:
        """Initialize last message sensor."""
        super().__init__(controller, entry)
        self._attr_unique_id = f"{entry.entry_id}_last_message"

    @property
    def native_value(self) -> str:
        """Return the last message text (truncated to 255 chars for HA state)."""
        last = self._controller.last_announcement
        if not last:
            return "Idle"
        return str(last.get("message", "Idle"))[:255]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return metadata for the last announcement."""
        last = self._controller.last_announcement
        if not last:
            return {"history": []}
        return {
            "mode": last.get("mode"),
            "targets": last.get("targets"),
            "volume": last.get("volume"),
            "sender": last.get("sender"),
            "timestamp": last.get("timestamp"),
            "history": list(self._controller.history)[:10],
        }


class SonosIntercomLastReplySensor(_BaseIntercomSensor):
    """Sensor showing the most recent quick-reply from a kid's room."""

    _attr_translation_key = "last_reply"
    _attr_icon = "mdi:message-reply-text-outline"

    def __init__(
        self, controller: SonosIntercomController, entry: ConfigEntry
    ) -> None:
        """Initialize last reply sensor."""
        super().__init__(controller, entry)
        self._attr_unique_id = f"{entry.entry_id}_last_reply"

    @property
    def native_value(self) -> str:
        """Return formatted last kid reply."""
        reply = self._controller.last_reply
        if not reply:
            return "No replies yet"
        return f"{reply.get('room')}: {reply.get('message')}"[:255]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return structured attributes for the last kid reply."""
        reply = self._controller.last_reply
        if not reply:
            return {}
        return {
            "room": reply.get("room"),
            "message": reply.get("message"),
            "timestamp": reply.get("timestamp"),
        }
