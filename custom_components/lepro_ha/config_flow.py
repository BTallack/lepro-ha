from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak, async_discovered_service_info
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS
from lepro_bluetooth import Found, Unreachable, recognize
from lepro_bluetooth.models import TESTED

from .const import CONNECTED, DOMAIN
from .coordinator import make_strip


def title_of(found: Found) -> str:
    return f"Lepro {found.model or 'light'} {found.mac.replace(':', '')[-4:]}"


class LeproConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._found: Found | None = None
        self._nearby: dict[str, Found] = {}

    async def async_step_bluetooth(self, discovery_info: BluetoothServiceInfoBleak) -> ConfigFlowResult:
        await self.async_set_unique_id(discovery_info.address)
        self._abort_if_unique_id_configured()
        found = recognize(discovery_info.device, discovery_info.advertisement)
        if not found or found.refusal:
            return self.async_abort(reason="not_supported")
        return await self._ask(found)

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            found = self._nearby[user_input[CONF_ADDRESS]]
            await self.async_set_unique_id(found.address, raise_on_progress=False)
            self._abort_if_unique_id_configured()
            return await self._ask(found)
        known = self._async_current_ids(include_ignore=False)
        for info in async_discovered_service_info(self.hass, connectable=True):
            found = recognize(info.device, info.advertisement)
            if found and not found.refusal and found.address not in known:
                self._nearby[found.address] = found
        if not self._nearby:
            return self.async_abort(reason="no_devices_found")
        names = {address: f"{title_of(found)} ({found.signal} dBm)" for address, found in self._nearby.items()}
        return self.async_show_form(step_id="user", data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(names)}))

    async def _ask(self, found: Found) -> ConfigFlowResult:
        self._found = found
        self.context["title_placeholders"] = {"name": title_of(found)}
        return await (self.async_step_confirm() if found.support == TESTED else self.async_step_untested())

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._confirm("confirm", user_input)

    async def async_step_untested(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._confirm("untested", user_input)

    async def _confirm(self, step: str, user_input: dict[str, Any] | None) -> ConfigFlowResult:
        errors, name = {}, title_of(self._found)
        if user_input is not None:
            strip = make_strip(self.hass, self._found.address)
            try:
                await strip.connect()
            except Unreachable:
                errors["base"] = "cannot_connect"
            else:
                self.hass.data.setdefault(CONNECTED, {})[strip.address] = strip
                return self.async_create_entry(title=name, data={CONF_ADDRESS: self._found.address})
        self._set_confirm_only()
        return self.async_show_form(step_id=step, description_placeholders={"name": name}, errors=errors)
