import pytest
from conftest import SECOND, add, advert
from homeassistant.config_entries import SOURCE_BLUETOOTH, SOURCE_USER
from homeassistant.const import CONF_ADDRESS
from homeassistant.data_entry_flow import FlowResultType
from lepro_bluetooth.fake import ADDRESS

from custom_components.lepro_ha.const import DOMAIN


async def start(hass, source, data=None):
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": source}, data=data)


@pytest.mark.parametrize(("address", "step", "title"), [(ADDRESS, "confirm", "Lepro S1-5 EEFF"), (SECOND, "untested", "Lepro S2 EE01")])
async def test_a_light_is_discovered(hass, strips, address, step, title):
    asked = await start(hass, SOURCE_BLUETOOTH, advert(address))
    assert (asked["type"], asked["step_id"]) == (FlowResultType.FORM, step)
    strips[address].reachable = False
    failed = await hass.config_entries.flow.async_configure(asked["flow_id"], {})
    assert failed["errors"] == {"base": "cannot_connect"}
    strips[address].reachable = True
    made = await hass.config_entries.flow.async_configure(asked["flow_id"], {})
    await hass.async_block_till_done()
    assert (made["type"], made["title"], made["data"]) == (FlowResultType.CREATE_ENTRY, title, {CONF_ADDRESS: address})
    assert [link.is_connected for link in strips[address].links] == [True]
    again = await start(hass, SOURCE_BLUETOOTH, advert(address))
    assert again["reason"] == "already_configured"


async def test_a_model_without_bluetooth_control_is_refused(hass):
    for pid in (23, 77):
        assert (await start(hass, SOURCE_BLUETOOTH, advert(pid=pid)))["reason"] == "not_supported"


async def test_a_light_is_picked_by_hand(hass, strips):
    await add(hass)
    asked = await start(hass, SOURCE_USER)
    assert ADDRESS not in asked["data_schema"].schema[CONF_ADDRESS].container
    asked = await hass.config_entries.flow.async_configure(asked["flow_id"], {CONF_ADDRESS: SECOND})
    made = await hass.config_entries.flow.async_configure(asked["flow_id"], {})
    assert made["type"] is FlowResultType.CREATE_ENTRY
    for strip in strips.values():
        strip.reachable = False
    assert (await start(hass, SOURCE_USER))["reason"] == "no_devices_found"
