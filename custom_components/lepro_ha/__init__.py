from __future__ import annotations

from homeassistant.components import bluetooth
from homeassistant.const import CONF_ADDRESS, EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .coordinator import LeproConfigEntry, LeproCoordinator
from .services import async_setup_services

PLATFORMS = [Platform.LIGHT, Platform.SWITCH]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: LeproConfigEntry) -> bool:
    coordinator = entry.runtime_data = LeproCoordinator(hass, entry)
    if coordinator.linked:
        await coordinator.async_config_entry_first_refresh()

    @callback
    def heard(info: bluetooth.BluetoothServiceInfoBleak, change: bluetooth.BluetoothChange) -> None:
        # A strip only announces itself while nobody is connected to it, so this is the moment to come back.
        if coordinator.misses_it:
            hass.async_create_task(coordinator.async_request_refresh())

    async def stop(_: Event) -> None:
        await coordinator.strip.close()

    entry.async_on_unload(
        bluetooth.async_register_callback(hass, heard, {"address": entry.data[CONF_ADDRESS], "connectable": True}, bluetooth.BluetoothScanningMode.PASSIVE)
    )
    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LeproConfigEntry) -> bool:
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_shutdown()
        entry.runtime_data.stay()
        await entry.runtime_data.strip.close()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: LeproConfigEntry) -> None:
    bluetooth.async_rediscover_address(hass, entry.data[CONF_ADDRESS])
