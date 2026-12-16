"""Data coordinator for Beckhoff ADS symbols."""

import logging
from datetime import timedelta
from typing import Any

import pyads
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .const import (
    CONF_AMS_NET_ID,
    CONF_SCAN_INTERVAL,
    CONF_SYMBOLS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)


class BeckhoffAdsCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Poll configured PLC symbols through ADS."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator from a config entry."""
        self.host = entry.options.get(CONF_HOST, entry.data[CONF_HOST])
        self.ams_net_id = entry.options.get(
            CONF_AMS_NET_ID, entry.data[CONF_AMS_NET_ID]
        )
        self.port = entry.options.get(CONF_PORT, entry.data[CONF_PORT])
        self.symbols = entry.options.get(CONF_SYMBOLS, entry.data[CONF_SYMBOLS])
        super().__init__(
            hass,
            logger=logging.getLogger(__name__),
            name=DOMAIN,
            update_interval=timedelta(
                seconds=entry.options.get(
                    CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                )
            ),
        )

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch all configured symbol values in an executor thread."""
        try:
            return await self.hass.async_add_executor_job(self._read_values)
        except Exception as err:
            raise UpdateFailed(f"ADS read failed: {err}") from err

    def _read_values(self) -> dict[str, Any]:
        """Read configured symbols from the PLC."""
        with pyads.Connection(
            self.ams_net_id,
            self.port,
            ip_address=self.host,
        ) as plc:
            return {
                name: plc.read_by_name(name)
                for name in self.symbols
            }