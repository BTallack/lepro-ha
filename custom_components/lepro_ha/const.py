from __future__ import annotations

from homeassistant.util.hass_dict import HassKey
from lepro_bluetooth import Strip

DOMAIN = "lepro_ha"
# A strip that the config flow connected to, for the entry it creates. An S1-5 was seen staying silent when dropped and called again at once.
CONNECTED: HassKey[dict[str, Strip]] = HassKey(DOMAIN)
