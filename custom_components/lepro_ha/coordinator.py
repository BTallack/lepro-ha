from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

from bleak_retry_connector import BleakClientWithServiceCache, establish_connection
from homeassistant.components import bluetooth
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util.color import color_temperature_to_rgb
from lepro_bluetooth import Found, State, Strip, Unreachable, recognize
from lepro_bluetooth.protocol import BLACK, Color

from .const import AUTO_DISCONNECT, CONNECTED, CONNECTION, DOMAIN

_LOGGER = logging.getLogger(__name__)
# Also keeps the link open, which the strip needs, and notices what its own button changed.
LOOK_AGAIN = timedelta(seconds=30)
# With the automatic disconnection, every look needs a new connection.
LOOK_SELDOM = timedelta(minutes=5)
IDLE = 60
# Orders for several segments come one by one. This is how long the first one waits for the others.
TOGETHER = 0.02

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
        self._turn = asyncio.Lock()
        self._waiting: dict[int, frozenset[str]] = {}
        self._tickets = 0
        self._paint: dict[int, Color] = {}
        self._leaving: CALLBACK_TYPE | None = None
        self._pace()

    @property
    def linked(self) -> bool:
        """Whether Home Assistant may connect to the strip at all."""
        return self.config_entry.options.get(CONNECTION, True)

    @property
    def brief(self) -> bool:
        """Whether it hangs up when nobody uses the strip."""
        return self.config_entry.options.get(AUTO_DISCONNECT, False)

    @property
    def misses_it(self) -> bool:
        return self.linked and not self.strip.connected and not (self.brief and self.last_update_success)

    def _pace(self) -> None:
        self.update_interval = (LOOK_SELDOM if self.brief else LOOK_AGAIN) if self.linked else None

    async def choose(self, option: str, on: bool) -> None:
        self.stay()
        self.hass.config_entries.async_update_entry(self.config_entry, options={**self.config_entry.options, option: on})
        self._pace()
        if self.linked:
            await self.async_refresh()
        else:
            await self._hang_up()
            self.last_update_success = False
            self.async_update_listeners()

    @callback
    def stay(self) -> None:
        if self._leaving:
            self._leaving()
            self._leaving = None

    async def _hang_up(self, _: Any = None) -> None:
        self._leaving = None
        async with self._turn:
            # An order that came first set a new time to leave.
            if not self._leaving:
                await self.strip.close()

    async def _async_update_data(self) -> State:
        if not self.linked:
            raise UpdateFailed("Disconnected on purpose")
        try:
            state = await self.strip.state()
            if not self.linked or self.brief and not self._leaving and not self._waiting:
                await self.strip.close()
            if not self.linked:
                raise UpdateFailed("Disconnected on purpose")
            return state
        except Unreachable as error:
            reason = bluetooth.async_address_reachability_diagnostics(self.hass, self.strip.address, bluetooth.BluetoothReachabilityIntent.CONNECTION)
            raise UpdateFailed(f"{error} ({reason})") from error

    @callback
    def _reported(self, _: dict) -> None:
        self.async_set_updated_data(self.strip.shown)

    @callback
    def _lost(self) -> None:
        if self.brief:
            return
        self.async_set_update_error(UpdateFailed("The strip hung up"))
        self.hass.async_create_task(self.async_request_refresh())

    async def order(self, changes: frozenset[str], work: Callable[[], Awaitable[None]]) -> None:
        """Runs one order at a time. One that a newer order replaces is dropped, so a slider never builds up a queue."""
        self._tickets += 1
        ticket = self._tickets
        self._waiting[ticket] = changes
        try:
            async with self._turn:
                if any(other > ticket and newer >= changes for other, newer in self._waiting.items()):
                    return
                if not self.linked:
                    raise HomeAssistantError(translation_domain=DOMAIN, translation_key="disconnected")
                self.stay()
                try:
                    await work()
                except Unreachable as error:
                    raise HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="unreachable", translation_placeholders={"reason": str(error)}
                    ) from error
                finally:
                    if self.brief:
                        self.stay()
                        self._leaving = async_call_later(self.hass, IDLE, self._hang_up)
                self.async_set_updated_data(self.strip.shown)
        finally:
            del self._waiting[ticket]

    @property
    def segments(self) -> list[Color]:
        """What each segment shows, once the brightness of the whole strip is left out."""
        state = self.data
        if not state.on:
            return [BLACK] * self.strip.count
        if state.kelvin:
            return [tuple(round(part) for part in color_temperature_to_rgb(state.kelvin))] * self.strip.count
        return state.colors or [BLACK] * self.strip.count

    async def paint(self, segment: int, color: Color) -> None:
        self._paint[segment] = color

        async def work() -> None:
            await asyncio.sleep(TOGETHER)
            paint, self._paint = self._paint, {}
            now = self.segments
            colors = [paint.get(i, color) for i, color in enumerate(now)]
            if not paint or colors == now and self.data.effect in ("", "solid"):
                return
            if any(color != BLACK for color in colors):
                await self.strip.show(colors, self.data.level)
            else:
                # The look stays in the strip, for the next time it is switched on.
                await self.strip.power(False)

        await self.order(frozenset({f"segment {segment}"}), work)
