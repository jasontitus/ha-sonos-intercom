"""Select entity for choosing the Sonos Intercom pre-announcement chime."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CHIME_STYLES, DOMAIN
from .intercom import SonosIntercomController


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Sonos Intercom chime selector entity."""
    controller: SonosIntercomController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SonosIntercomChimeSelect(controller, entry)])


class SonosIntercomChimeSelect(SelectEntity):
    """Select entity controlling the pre-announcement chime style."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "chime_style"
    _attr_icon = "mdi:bell-ring-outline"
    _attr_options = list(CHIME_STYLES)

    def __init__(
        self, controller: SonosIntercomController, entry: ConfigEntry
    ) -> None:
        """Initialize chime select entity."""
        self._controller = controller
        self._attr_unique_id = f"{entry.entry_id}_chime_style"
        self._attr_device_info = controller.device_info

    async def async_added_to_hass(self) -> None:
        """Subscribe to controller updates."""
        self.async_on_remove(
            self._controller.async_add_listener(self.async_write_ha_state)
        )

    @property
    def current_option(self) -> str:
        """Return active chime style."""
        return self._controller.chime_style

    async def async_select_option(self, option: str) -> None:
        """Select a new chime style."""
        self._controller.set_chime_style(option)
