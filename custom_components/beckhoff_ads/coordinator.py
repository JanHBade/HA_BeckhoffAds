"""Data coordinator for Beckhoff ADS symbols."""

import logging
import math
from ctypes import sizeof
from datetime import timedelta
from threading import RLock
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant, callback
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
        self._connection: Any | None = None
        self._connection_lock = RLock()
        self._notification_handles: dict[str, tuple[int, int]] = {}
        self._notification_callbacks: dict[str, Any] = {}
        self._poll_symbols = set(self.symbols)
        self._initial_read_complete = False
        self._stopped = False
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

    async def async_start(self) -> None:
        """Open the ADS connection and register supported notifications."""
        self._stopped = False
        await self.hass.async_add_executor_job(self._connect_and_subscribe)

    async def async_stop(self) -> None:
        """Remove ADS notifications and close the persistent connection."""
        self._stopped = True
        await self.hass.async_add_executor_job(self._close_connection)

    async def _async_update_data(self) -> dict[str, Any]:
        """Fetch all configured symbol values in an executor thread."""
        try:
            return await self.hass.async_add_executor_job(self._read_values)
        except Exception as err:
            raise UpdateFailed(f"ADS read failed: {err}") from err

    def _read_values(self) -> dict[str, Any]:
        """Read initial values and symbols without notification support."""
        with self._connection_lock:
            self._ensure_connection()
            names = (
                set(self.symbols)
                if not self._initial_read_complete
                else self._poll_symbols
            )
            try:
                values = self._read_symbols(names)
            except Exception:
                self._close_connection()
                self._connect_and_subscribe()
                values = self._read_symbols(set(self.symbols))

            self._initial_read_complete = True
            return {**(self.data or {}), **values}

    def _read_symbols(self, names: set[str]) -> dict[str, Any]:
        """Read selected symbols over the persistent ADS connection."""
        if not names:
            if self._connection is None or self._connection.read_state() is None:
                raise ConnectionError("ADS connection is not responding")
            return {}
        if self._connection is None:
            raise ConnectionError("ADS connection is not open")
        return {
            name: self._connection.read_by_name(name)
            for name in names
        }

    def _connect_and_subscribe(self) -> None:
        """Open a connection and register notifications where supported."""
        import pyads

        with self._connection_lock:
            if self._connection is not None:
                return

            connection = pyads.Connection(
                self.ams_net_id,
                self.port,
                ip_address=self.host,
            )
            connection.open()
            self._connection = connection
            self._poll_symbols = set(self.symbols)

            for name, plc_type in self.symbols.items():
                data_type = self._notification_data_type(plc_type)
                if data_type is None:
                    continue

                def on_notification(
                    _handle: int,
                    _symbol_name: str,
                    _timestamp: Any,
                    value: Any,
                    symbol_name: str = name,
                ) -> None:
                    self.hass.add_job(
                        self._handle_notification, symbol_name, value
                    )

                callback = connection.notification(data_type)(on_notification)
                try:
                    handles = connection.add_device_notification(
                        name,
                        pyads.NotificationAttrib(sizeof(data_type)),
                        callback,
                    )
                except Exception as err:
                    self.logger.debug(
                        "Notifications unavailable for %s; polling it instead: %s",
                        name,
                        err,
                    )
                    continue
                if handles is not None:
                    self._notification_handles[name] = handles
                    self._notification_callbacks[name] = callback
                    self._poll_symbols.discard(name)

            self.logger.debug(
                "ADS notifications registered for %d/%d selected symbols",
                len(self._notification_handles),
                len(self.symbols),
            )

    def _notification_data_type(self, plc_type: str) -> type | None:
        """Return a ctypes type for notification-safe scalar PLC values."""
        import pyads

        type_name = normalize_plc_type(plc_type)
        if (
            type_name in {"STRING", "WSTRING"}
            or type_name.startswith(("STRING(", "WSTRING("))
        ):
            return None
        if type_name != "BOOL" and not is_writable_type(plc_type):
            return None
        return getattr(pyads, f"PLCTYPE_{type_name}", None)

    def _ensure_connection(self) -> None:
        """Open the persistent ADS connection when it is not available."""
        if self._connection is None:
            self._connect_and_subscribe()

    def _close_connection(self) -> None:
        """Remove registered notification handles and close the connection."""
        with self._connection_lock:
            connection = self._connection
            if connection is None:
                return

            for handles in self._notification_handles.values():
                try:
                    connection.del_device_notification(*handles)
                except Exception as err:
                    self.logger.debug("Could not remove ADS notification: %s", err)

            self._notification_handles.clear()
            self._notification_callbacks.clear()
            self._connection = None
            connection.close()

    @callback
    def _handle_notification(self, name: str, value: Any) -> None:
        """Apply a callback value on Home Assistant's event loop."""
        if self._stopped or self.data is None:
            return
        self.async_set_updated_data({**self.data, name: value})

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

        written_value = await self.hass.async_add_executor_job(
            self._write_value, name, value_to_write
        )
        if self.data is not None:
            self.async_set_updated_data({**self.data, name: written_value})
        await self.async_request_refresh()

    def _write_value(self, name: str, value: bool | int | float) -> Any:
        """Perform the blocking ADS write in an executor thread."""
        with self._connection_lock:
            self._ensure_connection()
            if self._connection is None:
                raise ConnectionError("ADS connection is not open")
            try:
                self._connection.write_by_name(name, value)
                return self._connection.read_by_name(name)
            except Exception:
                self._close_connection()
                self._connect_and_subscribe()
                if self._connection is None:
                    raise ConnectionError("Could not restore ADS connection")
                self._connection.write_by_name(name, value)
                return self._connection.read_by_name(name)