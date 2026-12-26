from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from lepro_bluetooth import Found, State, Strip, Unreachable, recognize

from .const import CONNECTED

_LOGGER = logging.getLogger(__name__)
# Also keeps the link open, which the strip needs, and notices what its own button changed.
LOOK_AGAIN = timedelta(seconds=30)

type LeproConfigEntry = ConfigEntry[LeproCoordinator]


def make_strip(hass: HomeAssistant, address: str) -> Strip:
    """A strip reached through the adapters and the proxies of Home Assistant."""

    async def find(address: str) -> Found | None:
        info = bluetooth.async_last_service_info(hass, address, connectable=True)
        return recognize(info.device, info.advertisement) if info else None

    async def dial(found: Found, on_lost: Any) -> BleakClientWithServiceCache:
        return await establish_connection(
            BleakClientWithServiceCache,
            found.device,
            found.name,
            on_lost,
            ble_device_callback=lambda: bluetooth.async_ble_device_from_address(hass, address, connectable=True) or found.device,
        )

    return Strip(address, dial, find)


class LeproCoordinator(DataUpdateCoordinator[State]):
    config_entry: LeproConfigEntry

    def __init__(self, hass: HomeAssistant, entry: LeproConfigEntry) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=entry.title, update_interval=LOOK_AGAIN)
        address = entry.data[CONF_ADDRESS]
        self.strip = hass.data.get(CONNECTED, {}).pop(address, None) or make_strip(hass, address)
        self.strip.on_report, self.strip.on_lost = self._reported, self._lost

    async def _async_update_data(self) -> State:
        try:
            return await self.strip.state()
        except Unreachable as error:
            reason = bluetooth.async_address_reachability_diagnostics(self.hass, self.strip.address, bluetooth.BluetoothReachabilityIntent.CONNECTION)
            raise UpdateFailed(f"{error} ({reason})") from error

    @callback
    def _reported(self, _: dict) -> None:
        self.async_set_updated_data(self.strip.shown)

    @callback
    def _lost(self) -> None:
        self.async_set_update_error(UpdateFailed("The strip hung up"))
        self.hass.async_create_task(self.async_request_refresh())
