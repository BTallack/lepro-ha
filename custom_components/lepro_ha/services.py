from __future__ import annotations

import voluptuous as vol
from homeassistant.components.light import ATTR_BRIGHTNESS_PCT, ATTR_EFFECT, EFFECT_OFF, LightEntityFeature
from homeassistant.components.light import DOMAIN as LIGHT_DOMAIN
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service
from lepro_bluetooth.protocol import EFFECTS, MOST_COLORS

from .const import DOMAIN

BRIGHTNESS = {vol.Optional(ATTR_BRIGHTNESS_PCT): vol.All(vol.Coerce(int), vol.Range(min=1, max=100))}
COLOR = vol.All(vol.ExactSequence((cv.byte, cv.byte, cv.byte)), vol.Coerce(tuple))


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    def add(name: str, schema: dict) -> None:
        service.async_register_platform_entity_service(
            hass,
            DOMAIN,
            name,
            entity_domain=LIGHT_DOMAIN,
            schema=schema | BRIGHTNESS,
            func=f"async_{name}",
            required_features=[LightEntityFeature.EFFECT],
        )

    add(
        "show_colors",
        {
            vol.Required("colors"): vol.All(cv.ensure_list, vol.Length(min=1, max=MOST_COLORS), [COLOR]),
            vol.Optional(ATTR_EFFECT, default=EFFECT_OFF): vol.In([EFFECT_OFF, *EFFECTS]),
            vol.Optional("speed", default=50): vol.All(vol.Coerce(int), vol.Range(min=0, max=100)),
            vol.Optional("reverse", default=False): cv.boolean,
        },
    )
    add("play_scene", {vol.Required("scene"): cv.string})
