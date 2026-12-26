from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import AUTO_DISCONNECT, CONNECTION
from .coordinator import LeproConfigEntry, LeproCoordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(hass: HomeAssistant, entry: LeproConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities(LeproSwitch(entry.runtime_data, option) for option in (CONNECTION, AUTO_DISCONNECT))


class LeproSwitch(SwitchEntity):
    """Always available: it has to work while the strip belongs to another device."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    # Turning off a whole room must not disconnect the strip.
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: LeproCoordinator, option: str) -> None:
        self._coordinator, self._option = coordinator, option
        self._attr_translation_key = option
        self._attr_unique_id = f"{coordinator.config_entry.unique_id}_{option}"
        self._attr_device_info = DeviceInfo(connections={(CONNECTION_BLUETOOTH, coordinator.strip.address)})

    @property
    def is_on(self) -> bool:
        return self._coordinator.linked if self._option == CONNECTION else self._coordinator.brief

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._coordinator.choose(self._option, True)
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._coordinator.choose(self._option, False)
        self.async_write_ha_state()
