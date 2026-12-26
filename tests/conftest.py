from unittest.mock import patch

import pytest
from bleak.backends.device import BLEDevice
from bleak.backends.scanner import AdvertisementData
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak
from homeassistant.const import CONF_ADDRESS
from lepro_bluetooth.client import recognize
from lepro_bluetooth.fake import ADDRESS, FakeStrip
from lepro_bluetooth.protocol import ADVERTISED, COMPANY
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.lepro_ha.const import DOMAIN

SECOND = "AA:BB:CC:DD:EE:01"
LAMP = "AA:BB:CC:DD:EE:02"
MODELS = {ADDRESS: 45, SECOND: 101, LAMP: 34}


def advert(address=ADDRESS, pid=None):
    data = bytes((0xA0, 2, 1)) + bytes.fromhex(address.replace(":", "")) + (pid or MODELS[address]).to_bytes(4, "big")
    device = BLEDevice(address, "LP", {})
    adv = AdvertisementData("LP", {COMPANY: data}, {}, [ADVERTISED], None, -50, ())
    return BluetoothServiceInfoBleak(
        name="LP",
        address=address,
        rssi=-50,
        manufacturer_data=adv.manufacturer_data,
        service_data={},
        service_uuids=[ADVERTISED],
        source="local",
        device=device,
        advertisement=adv,
        connectable=True,
        time=0,
        tx_power=None,
    )


@pytest.fixture(autouse=True)
def custom(enable_custom_integrations, enable_bluetooth):
    return


@pytest.fixture
def strips():
    """The simulated lights, by address. An address taken out is no longer heard."""
    return {address: FakeStrip() for address in MODELS}


@pytest.fixture(autouse=True)
def radio(strips):
    async def connect(_, device, name, on_lost, **more):
        return await strips[device.address].dial(recognize(device, advert(device.address).advertisement), on_lost)

    def last(_, address, connectable=True):
        return advert(address) if address in strips and strips[address].reachable else None

    with (
        patch("custom_components.lepro_ha.coordinator.establish_connection", connect),
        patch("homeassistant.components.bluetooth.async_last_service_info", last),
        patch("custom_components.lepro_ha.config_flow.async_discovered_service_info", lambda *_, **__: [advert(a) for a, s in strips.items() if s.reachable]),
    ):
        yield


async def add(hass, address=ADDRESS):
    entry = MockConfigEntry(domain=DOMAIN, title=f"Lepro {address[-2:]}", unique_id=address, data={CONF_ADDRESS: address})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry
