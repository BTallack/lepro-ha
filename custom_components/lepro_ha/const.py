from __future__ import annotations

from homeassistant.util.hass_dict import HassKey
from lepro_bluetooth import Strip

DOMAIN = "lepro_ha"
# Options of the entry, so that they outlive a restart.
CONNECTION = "connection"
AUTO_DISCONNECT = "auto_disconnect"
# A strip that the config flow connected to, for the entry it creates. It saves a second connection right after the first.
CONNECTED: HassKey[dict[str, Strip]] = HassKey(DOMAIN)
