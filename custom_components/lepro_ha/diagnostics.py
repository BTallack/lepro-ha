from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import LeproConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: LeproConfigEntry) -> dict[str, Any]:
    """What a report about a model needs. The Bluetooth address and the title, which holds its end, stay out."""
    strip = entry.runtime_data.strip
    return {
        "product_id": strip.found.pid,
        "model": strip.found.model,
        "support": strip.found.support,
        "protocol_version": strip.found.version,
        "set_up_in_the_app": strip.found.owned,
        "signal": strip.found.signal,
        "firmware": strip.info.firmware,
        "leds": strip.count,
        "connected": strip.connected,
        "data_points": strip.raw,
    }
