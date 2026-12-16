"""Data coordinator for Beckhoff ADS symbols."""

import logging
import math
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
from homeassistant.exceptions import HomeAssistantError

from .const import (
    CONF_AMS_NET_ID,
    CONF_SCAN_INTERVAL,
    CONF_SYMBOLS,
    CONF_WRITABLE_SYMBOLS,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .plc_types import is_writable_type, normalize_plc_type, number_limits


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
        self.writable_symbols = set(
            entry.options.get(
                CONF_WRITABLE_SYMBOLS,
                entry.data.get(CONF_WRITABLE_SYMBOLS, []),
            )
        )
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

    async def async_write_symbol(self, name: str, value: bool | float) -> None:
        """Write a value only when the symbol was explicitly enabled."""
        if name not in self.writable_symbols or name not in self.symbols:
            raise HomeAssistantError(f"Write access is not enabled for {name}")

        plc_type = self.symbols[name]
        type_name = normalize_plc_type(plc_type)
        if not is_writable_type(plc_type):
            raise HomeAssistantError(f"PLC type {plc_type} is not writable")

        if type_name == "BOOL":
            if not isinstance(value, bool):
                raise HomeAssistantError(f"Expected a boolean value for {name}")
            value_to_write: bool | int | float = value
        else:
            limits = number_limits(plc_type)
            if (
                limits is None
                or isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not math.isfinite(value)
            ):
                raise HomeAssistantError(f"Invalid numeric value for {name}")

            minimum, maximum, step = limits
            if not minimum <= value <= maximum:
                raise HomeAssistantError(
                    f"Value for {name} must be between {minimum} and {maximum}"
                )
            if step == 1.0 and int(value) != value:
                raise HomeAssistantError(f"PLC type {plc_type} requires an integer")
            value_to_write = int(value) if step == 1.0 else float(value)

        await self.hass.async_add_executor_job(
            self._write_value, name, value_to_write
        )
        await self.async_request_refresh()

    def _write_value(self, name: str, value: bool | int | float) -> None:
        """Perform the blocking ADS write in an executor thread."""
        with pyads.Connection(
            self.ams_net_id,
            self.port,
            ip_address=self.host,
        ) as plc:
            plc.write_by_name(name, value)