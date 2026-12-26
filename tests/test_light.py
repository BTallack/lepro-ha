from datetime import timedelta

import pytest
from conftest import LAMP, SECOND, add
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.setup import async_setup_component
from homeassistant.util import dt
from lepro_bluetooth import protocol
from lepro_bluetooth.fake import ADDRESS
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from custom_components.lepro_ha.const import DOMAIN
from custom_components.lepro_ha.diagnostics import async_get_config_entry_diagnostics

LIGHT = "light.lepro_ff"
RED, GREEN, BLUE = (255, 0, 0), (0, 255, 0), (0, 0, 255)


async def call(hass, name, domain="light", entity=LIGHT, **data):
    await hass.services.async_call(domain, name, {"entity_id": entity, **data}, blocking=True)
    return hass.states.get(entity)


async def later(hass, seconds=31):
    async_fire_time_changed(hass, dt.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_power_brightness_and_colors(hass, strips):
    await add(hass)
    points = strips[ADDRESS].points
    assert hass.states.get(LIGHT).state == STATE_ON
    assert (await call(hass, "turn_off")).state == STATE_OFF and points["d1"] == 0
    assert (await call(hass, "turn_on")).state == STATE_ON and points["d1"] == 1
    state = await call(hass, "turn_on", hs_color=[240, 100], brightness=128)
    assert (points["d2"], points["d5"]) == (protocol.COLOR, protocol.hsv(BLUE, 128 / 255))
    assert (state.attributes["color_mode"], state.attributes["hs_color"], state.attributes["brightness"]) == ("hs", (240, 100), 128)
    state = await call(hass, "turn_on", color_temp_kelvin=4600)
    assert (points["d2"], points["d3"], points["d4"]) == (protocol.WHITE, 502, 500)
    assert (state.attributes["color_mode"], state.attributes["color_temp_kelvin"], state.attributes["effect"]) == ("color_temp", 4600, "off")
    await call(hass, "turn_on", brightness=255)
    assert (points["d2"], points["d3"]) == (protocol.WHITE, 1000)


async def test_effects(hass, strips):
    await add(hass)
    strip = strips[ADDRESS]
    assert set(hass.states.get(LIGHT).attributes["effect_list"]) == set(protocol.EFFECTS) - {"solid"} | {"off"}
    state = await call(hass, "turn_on", hs_color=[120, 100], effect="comet")
    assert state.attributes["effect"] == "comet" and state.attributes["hs_color"] == (120, 100)
    state = await call(hass, "turn_on", effect="move")
    assert state.attributes["effect"] == "move" and strip.colors[0] == GREEN and len(set(strip.colors)) == 6
    state = await call(hass, "turn_on", brightness=51)
    assert state.attributes["effect"] == "move" and strip.points["d52"] == 200
    state = await call(hass, "turn_on", hs_color=[0, 100])
    assert state.attributes["effect"] == "off" and strip.colors == [RED] * 25


async def test_own_actions(hass, strips):
    await add(hass)
    strip = strips[ADDRESS]
    await call(hass, "show_colors", DOMAIN, colors=[[255, 0, 0], [0, 0, 255]], effect="move", speed=80, reverse=True, brightness_pct=40)
    look = protocol.read_scene(strip.points["d50"], 25)
    assert (look.colors, look.effect, look.speed, look.reverse, strip.points["d52"]) == (protocol.stretch([RED, BLUE], 25), "move", 80, True, 400)
    scene = "N01:P10001303030F300101U7V3000640000E1;"
    state = await call(hass, "play_scene", DOMAIN, scene=scene)
    assert (strip.points["d50"], strip.points["d52"], state.attributes["effect"]) == (scene, 400, None)
    with pytest.raises(ServiceValidationError):
        await call(hass, "play_scene", DOMAIN, scene="hello")


async def test_a_native_scene_brings_the_look_back(hass, strips):
    await add(hass)
    await call(hass, "turn_on", hs_color=[240, 100], brightness=128, effect="breathe")
    before = strips[ADDRESS].points["d50"], strips[ADDRESS].points["d52"]
    await hass.async_block_till_done()
    assert await async_setup_component(hass, "scene", {})
    await hass.services.async_call("scene", "create", {"scene_id": "kept", "snapshot_entities": [LIGHT]}, blocking=True)
    await call(hass, "turn_on", color_temp_kelvin=2700)
    await hass.services.async_call("scene", "turn_on", {"entity_id": "scene.kept"}, blocking=True)
    assert (strips[ADDRESS].points["d50"], strips[ADDRESS].points["d52"]) == before


async def test_a_lamp_only_gets_what_is_expected_to_work(hass):
    await add(hass, LAMP)
    state = hass.states.get("light.lepro_02")
    assert state.attributes["supported_color_modes"] == ["brightness"] and "effect_list" not in state.attributes
    assert (await call(hass, "turn_on", entity="light.lepro_02", brightness=128)).attributes["brightness"] == 128


async def test_several_lights_stay_apart(hass, strips):
    entries = [await add(hass), await add(hass, SECOND)]
    await call(hass, "turn_off", entity="light.lepro_01")
    assert (strips[ADDRESS].points["d1"], strips[SECOND].points["d1"]) == (1, 0)
    await hass.config_entries.async_unload(entries[0].entry_id)
    assert not strips[ADDRESS].links[-1].is_connected and strips[SECOND].links[-1].is_connected


async def test_a_lost_light_comes_back(hass, strips):
    await add(hass)
    strip = strips[ADDRESS]
    strip.reachable = False
    strip.cut()
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    await later(hass)
    assert hass.states.get(LIGHT).state == STATE_UNAVAILABLE
    strip.reachable = True
    await later(hass, 70)
    assert hass.states.get(LIGHT).state == STATE_ON


async def test_a_change_made_elsewhere_is_noticed(hass, strips):
    await add(hass)
    strips[ADDRESS].links[-1].report({"d1": 0})
    assert hass.states.get(LIGHT).state == STATE_OFF
    strips[ADDRESS].points["d1"] = 1
    await later(hass)
    assert hass.states.get(LIGHT).state == STATE_ON


async def test_a_light_out_of_reach_is_tried_again(hass, strips):
    strips[ADDRESS].reachable = False
    entry = await add(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    strips[ADDRESS].reachable = True
    await later(hass, 60)
    assert entry.state is ConfigEntryState.LOADED
    strips[ADDRESS].reachable = False
    strips[ADDRESS].links[-1].is_connected = False
    with pytest.raises(HomeAssistantError, match="did not answer"):
        await call(hass, "turn_off")


async def test_diagnostics_hold_no_address(hass):
    found = await async_get_config_entry_diagnostics(hass, await add(hass))
    assert (found["product_id"], found["support"], found["leds"]) == (45, "tested", 25)
    assert ADDRESS not in str(found) and "EEFF" not in str(found)
