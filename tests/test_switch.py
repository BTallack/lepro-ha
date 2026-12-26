from datetime import timedelta

import pytest
from conftest import add
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt
from lepro_bluetooth.fake import ADDRESS
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.lepro_ha.coordinator import IDLE

LIGHT, CONNECTION, AUTO = "light.lepro_ff", "switch.lepro_ff_bluetooth_connection", "switch.lepro_ff_automatic_disconnection"


async def turn(hass, on, entity):
    await hass.services.async_call(entity.split(".")[0], f"turn_{on}", {"entity_id": entity}, blocking=True)
    await hass.async_block_till_done()


async def later(hass, seconds):
    async_fire_time_changed(hass, dt.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


def states(hass, *entities):
    return [hass.states.get(entity).state for entity in entities]


async def test_the_strip_is_lent_and_taken_back(hass, strips):
    entry, strip = await add(hass), strips[ADDRESS]
    assert states(hass, LIGHT, CONNECTION, AUTO) == [STATE_ON, STATE_ON, STATE_OFF]
    await turn(hass, "off", CONNECTION)
    assert states(hass, LIGHT, CONNECTION) == [STATE_UNAVAILABLE, STATE_OFF] and not strip.links[-1].is_connected
    links = len(strip.links)
    for seconds in (31, 400):
        await later(hass, seconds)
    with pytest.raises(HomeAssistantError, match="disconnected"):
        await entry.runtime_data.order(frozenset(), lambda: entry.runtime_data.strip.power(False))
    assert len(strip.links) == links
    await turn(hass, "on", CONNECTION)
    assert states(hass, LIGHT, CONNECTION) == [STATE_ON, STATE_ON] and strip.links[-1].is_connected


async def test_a_lent_strip_stays_lent_after_a_restart(hass, strips):
    entry, strip = await add(hass), strips[ADDRESS]
    await turn(hass, "off", CONNECTION)
    links, strip.reachable = len(strip.links), False
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED and len(strip.links) == links
    assert states(hass, LIGHT, CONNECTION) == [STATE_UNAVAILABLE, STATE_OFF]
    # Still used by the other device: Home Assistant waits for it.
    await turn(hass, "on", CONNECTION)
    assert states(hass, LIGHT, CONNECTION) == [STATE_UNAVAILABLE, STATE_ON]
    strip.reachable = True
    await later(hass, 31)
    assert states(hass, LIGHT, "light.lepro_ff_segment_25") == [STATE_ON, STATE_ON]


async def test_automatic_disconnection(hass, strips):
    entry, strip = await add(hass), strips[ADDRESS]
    await turn(hass, "on", AUTO)
    assert states(hass, LIGHT, AUTO) == [STATE_ON, STATE_ON] and not strip.links[-1].is_connected and not entry.runtime_data.misses_it
    await turn(hass, "off", LIGHT)
    assert strip.points["d1"] == 0 and strip.links[-1].is_connected
    await later(hass, IDLE + 1)
    assert not strip.links[-1].is_connected and states(hass, LIGHT) == [STATE_OFF]
    strip.points["d1"], links = 1, len(strip.links)
    await later(hass, 400)
    assert states(hass, LIGHT) == [STATE_ON] and len(strip.links) == links + 1 and not strip.links[-1].is_connected
    await turn(hass, "off", AUTO)
    assert strip.links[-1].is_connected
