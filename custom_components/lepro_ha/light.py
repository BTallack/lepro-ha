from __future__ import annotations

import colorsys
from collections.abc import Awaitable
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_HS_COLOR,
    EFFECT_OFF,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util.color import color_hs_to_RGB, color_RGB_to_hs
from lepro_bluetooth import Unreachable, protocol
from lepro_bluetooth.models import LIMITED
from lepro_bluetooth.protocol import Color

from .const import DOMAIN
from .coordinator import LeproConfigEntry, LeproCoordinator

PARALLEL_UPDATES = 1
STILL = "solid"
WHITE: Color = (255, 255, 255)
# With a single color, these would look like a still strip.
SEVERAL_COLORS = {"move", "gradient", "circle", "center", "twinkle", "alternate", "flow"}


async def async_setup_entry(hass: HomeAssistant, entry: LeproConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    async_add_entities([LeproLight(entry.runtime_data)])


def rainbow(color: Color) -> list[Color]:
    hue, saturation, _ = colorsys.rgb_to_hsv(*(part / 255 for part in color))
    turns = [colorsys.hsv_to_rgb((hue + i / 6) % 1, saturation if saturation > 0.1 else 1, 1) for i in range(6)]
    return [tuple(round(part * 255) for part in turn) for turn in turns]


class LeproLight(CoordinatorEntity[LeproCoordinator], LightEntity):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_translation_key = "strip"
    _attr_min_color_temp_kelvin = protocol.WARM
    _attr_max_color_temp_kelvin = protocol.COLD

    def __init__(self, coordinator: LeproCoordinator) -> None:
        super().__init__(coordinator)
        strip = self.strip = coordinator.strip
        self._attr_unique_id = coordinator.config_entry.unique_id
        self._attr_device_info = DeviceInfo(
            connections={(CONNECTION_BLUETOOTH, strip.address)},
            name=coordinator.config_entry.title,
            manufacturer="Lepro",
            model=strip.found.model or None,
            model_id=str(strip.found.pid) if strip.found.pid else None,
            sw_version=strip.info.firmware or None,
            hw_version=strip.info.hardware or None,
        )
        full = strip.found.support != LIMITED
        modes = {mode for key, mode in (("d4", ColorMode.COLOR_TEMP), ("d5", ColorMode.HS)) if full and key in strip.raw}
        self._attr_supported_color_modes = modes or {ColorMode.BRIGHTNESS}
        if full and "d50" in strip.raw:
            self._attr_supported_features = LightEntityFeature.EFFECT
            self._attr_effect_list = [EFFECT_OFF, *(name for name in protocol.EFFECTS if name != STILL)]
        self._adopt()

    def _adopt(self) -> None:
        state, modes = self.coordinator.data, self._attr_supported_color_modes
        self._attr_is_on = state.on
        self._attr_brightness = max(1, round(state.level * 255))
        self._attr_color_temp_kelvin = state.kelvin or None
        self._attr_hs_color = color_RGB_to_hs(*state.colors[0]) if state.colors else None
        wanted = ColorMode.COLOR_TEMP if state.kelvin else ColorMode.HS
        self._attr_color_mode = wanted if wanted in modes else next(iter(modes))
        if self._attr_supported_features & LightEntityFeature.EFFECT:
            self._attr_effect = EFFECT_OFF if state.kelvin or state.effect == STILL else state.effect or None

    @callback
    def _handle_coordinator_update(self) -> None:
        self._adopt()
        super()._handle_coordinator_update()

    async def _order(self, work: Awaitable[None]) -> None:
        try:
            await work
        except Unreachable as error:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="unreachable", translation_placeholders={"reason": str(error)}) from error
        self.coordinator.async_set_updated_data(self.strip.shown)

    async def async_turn_on(self, **kwargs: Any) -> None:
        now, effect = self.coordinator.data, kwargs.get(ATTR_EFFECT)
        level = kwargs[ATTR_BRIGHTNESS] / 255 if ATTR_BRIGHTNESS in kwargs else None
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            await self._order(self.strip.white(kwargs[ATTR_COLOR_TEMP_KELVIN], now.level if level is None else level))
        elif ATTR_HS_COLOR in kwargs or effect:
            colors = [color_hs_to_RGB(*kwargs[ATTR_HS_COLOR])] if ATTR_HS_COLOR in kwargs else now.colors or [WHITE]
            if effect in SEVERAL_COLORS and len(set(colors)) == 1:
                colors = rainbow(colors[0])
            await self._order(self.strip.show(colors, level, self._known(effect), now.speed, now.reverse))
        elif level is not None:
            await self._order(self.strip.dim(level))
        else:
            await self._order(self.strip.power(True))

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._order(self.strip.power(False))

    def _known(self, effect: str | None) -> str:
        return STILL if effect in (None, EFFECT_OFF) else effect

    async def async_show_colors(self, colors: list[Color], effect: str, speed: int, reverse: bool, brightness_pct: int | None = None) -> None:
        await self._order(self.strip.show(colors, None if brightness_pct is None else brightness_pct / 100, self._known(effect), speed, reverse))

    async def async_play_scene(self, scene: str, brightness_pct: int | None = None) -> None:
        try:
            text = protocol.check_scene(scene)
        except ValueError as error:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="bad_scene", translation_placeholders={"reason": str(error)}) from error
        level = self.coordinator.data.level if brightness_pct is None else brightness_pct / 100
        await self._order(self.strip.write({"d1": 1, "d2": protocol.SCENE, "d50": text, **protocol.brightness(protocol.SCENE, level, {})}))
