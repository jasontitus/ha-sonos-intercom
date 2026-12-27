"""Number entity for adjusting default Sonos Intercom announcement volume."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .intercom import SonosIntercomController


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the Sonos Intercom volume number entity."""
    controller: SonosIntercomController = hass.data[DOMAIN][entry.entry_id]
    async_add_entities([SonosIntercomVolumeNumber(controller, entry)])


class SonosIntercomVolumeNumber(NumberEntity):
    """Number entity controlling the default intercom announcement volume."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "default_volume"
    _attr_icon = "mdi:volume-high"
    _attr_native_min_value = 1.0
    _attr_native_step = 1.0
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(
        self, controller: SonosIntercomController, entry: ConfigEntry
    ) -> None:
        """Initialize volume number entity."""
        self._controller = controller
        self._attr_unique_id = f"{entry.entry_id}_default_volume"
        self._attr_device_info = controller.device_info

    async def async_added_to_hass(self) -> None:
        """Subscribe to controller updates."""
        self.async_on_remove(
            self._controller.async_add_listener(self.async_write_ha_state)
        )

    @property
    def native_max_value(self) -> float:
        """Cap slider at the configured safety max volume."""
        return float(self._controller.max_volume)

    @property
    def native_value(self) -> float:
        """Return active default volume."""
        return float(self._controller.default_volume)

    async def async_set_native_value(self, value: float) -> None:
        """Set a new default announcement volume."""
        self._controller.set_default_volume(int(round(value)))
