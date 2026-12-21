"""Config flow for the Beckhoff ADS integration."""

import logging

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CONF_AMS_NET_ID,
    CONF_SCAN_INTERVAL,
    CONF_SYMBOLS,
    CONF_WRITABLE_SYMBOLS,
    DEFAULT_ADS_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
)
from .plc_types import get_supported_symbols, is_writable_type

_LOGGER = logging.getLogger(__name__)


class BeckhoffAdsConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Beckhoff ADS."""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        """Configure a Beckhoff ADS target manually."""
        errors = {}
        if user_input is not None:
            try:
                symbols = await self.hass.async_add_executor_job(
                    _get_supported_symbols,
                    user_input[CONF_HOST],
                    user_input[CONF_AMS_NET_ID],
                    user_input[CONF_PORT],
                )
            except Exception as err:
                _LOGGER.error("Could not retrieve PLC symbols: %s", err)
                errors["base"] = "cannot_connect"
            else:
                if not symbols:
                    errors["base"] = "no_symbols_found"
                else:
                    unique_id = ":".join(
                        (
                            user_input[CONF_HOST],
                            user_input[CONF_AMS_NET_ID],
                            str(user_input[CONF_PORT]),
                        )
                    )
                    await self.async_set_unique_id(unique_id)
                    self._abort_if_unique_id_configured()
                    self._config_data = user_input
                    self._available_symbols = dict(symbols)
                    return await self.async_step_symbols()

        schema = vol.Schema(
            {
                vol.Required(CONF_HOST): str,
                vol.Required(CONF_AMS_NET_ID): str,
                vol.Required(CONF_PORT, default=DEFAULT_ADS_PORT): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=65535)
                ),
            }
        )
        return self.async_show_form(
            step_id="user", data_schema=schema, errors=errors
        )

    async def async_step_symbols(self, user_input=None):
        """Let the user choose scalar PLC symbols to expose as entities."""
        errors = {}
        if user_input is not None:
            selected_symbols = user_input.get(CONF_SYMBOLS, [])
            writable_symbols = user_input.get(CONF_WRITABLE_SYMBOLS, [])
            if not selected_symbols:
                errors["base"] = "no_symbols_selected"
            elif not set(writable_symbols).issubset(selected_symbols):
                errors["base"] = "writable_symbols_must_be_selected"
            elif any(
                name not in self._available_symbols
                or not is_writable_type(self._available_symbols[name])
                for name in writable_symbols
            ):
                errors["base"] = "invalid_writable_symbols"
            else:
                symbols = {
                    name: self._available_symbols[name]
                    for name in selected_symbols
                    if name in self._available_symbols
                }
                return self.async_create_entry(
                    title=f"Beckhoff ADS ({self._config_data[CONF_HOST]})",
                    data={**self._config_data, CONF_SYMBOLS: symbols},
                    options={CONF_WRITABLE_SYMBOLS: writable_symbols},
                )

        options = [
            {"value": name, "label": f"{name} ({plc_type})"}
            for name, plc_type in self._available_symbols.items()
        ]
        writable_options = [
            {"value": name, "label": f"{name} ({plc_type})"}
            for name, plc_type in self._available_symbols.items()
            if is_writable_type(plc_type)
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_SYMBOLS): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options,
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(CONF_WRITABLE_SYMBOLS, default=[]): (
                    selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=writable_options,
                            multiple=True,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="symbols", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the options flow handler."""
        return BeckhoffAdsOptionsFlow()


class BeckhoffAdsOptionsFlow(config_entries.OptionsFlow):
    """Handle options for an existing Beckhoff ADS target."""

    async def async_step_init(self, user_input=None):
        """Edit connection settings and refresh the available symbols."""
        errors = {}
        if user_input is not None:
            try:
                symbols = await self.hass.async_add_executor_job(
                    _get_supported_symbols,
                    user_input[CONF_HOST],
                    user_input[CONF_AMS_NET_ID],
                    user_input[CONF_PORT],
                )
            except Exception as err:
                _LOGGER.error("Could not retrieve PLC symbols: %s", err)
                errors["base"] = "cannot_connect"
            else:
                if not symbols:
                    errors["base"] = "no_symbols_found"
                else:
                    self._pending_options = user_input
                    self._available_symbols = dict(symbols)
                    return await self.async_step_symbols()

        current_options = {
            **self.config_entry.data,
            **self.config_entry.options,
        }

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_HOST,
                    default=current_options[CONF_HOST],
                ): str,
                vol.Required(
                    CONF_AMS_NET_ID,
                    default=current_options[CONF_AMS_NET_ID],
                ): str,
                vol.Required(
                    CONF_PORT,
                    default=current_options[CONF_PORT],
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=current_options.get(
                        CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL
                    ),
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=3600)),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=schema, errors=errors
        )

    async def async_step_symbols(self, user_input=None):
        """Let the user update the selected PLC symbols."""
        errors = {}
        if user_input is not None:
            selected_symbols = user_input.get(CONF_SYMBOLS, [])
            writable_symbols = user_input.get(CONF_WRITABLE_SYMBOLS, [])
            if not selected_symbols:
                errors["base"] = "no_symbols_selected"
            elif not set(writable_symbols).issubset(selected_symbols):
                errors["base"] = "writable_symbols_must_be_selected"
            elif any(
                name not in self._available_symbols
                or not is_writable_type(self._available_symbols[name])
                for name in writable_symbols
            ):
                errors["base"] = "invalid_writable_symbols"
            else:
                symbols = {
                    name: self._available_symbols[name]
                    for name in selected_symbols
                    if name in self._available_symbols
                }
                return self.async_create_entry(
                    title="",
                    data={
                        **self._pending_options,
                        CONF_SYMBOLS: symbols,
                        CONF_WRITABLE_SYMBOLS: writable_symbols,
                    },
                )

        current_options = {
            **self.config_entry.data,
            **self.config_entry.options,
        }
        current_symbols = current_options[CONF_SYMBOLS]
        selected_by_default = [
            name for name in current_symbols if name in self._available_symbols
        ]
        current_writable_symbols = current_options.get(
            CONF_WRITABLE_SYMBOLS, []
        )
        writable_by_default = [
            name
            for name in current_writable_symbols
            if name in selected_by_default
            and is_writable_type(self._available_symbols[name])
        ]
        options = [
            {"value": name, "label": f"{name} ({plc_type})"}
            for name, plc_type in self._available_symbols.items()
        ]
        writable_options = [
            {"value": name, "label": f"{name} ({plc_type})"}
            for name, plc_type in self._available_symbols.items()
            if is_writable_type(plc_type)
        ]
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SYMBOLS,
                    default=selected_by_default,
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options,
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
                vol.Required(
                    CONF_WRITABLE_SYMBOLS,
                    default=writable_by_default,
                ): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=writable_options,
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                ),
            }
        )
        return self.async_show_form(
            step_id="symbols", data_schema=schema, errors=errors
        )


def _test_connection(host: str, ams_net_id: str, port: int) -> None:
    """Open an ADS connection and query the target device information."""
    import pyads

    with pyads.Connection(ams_net_id, port, ip_address=host) as plc:
        plc.read_device_info()


def _get_supported_symbols(
    host: str, ams_net_id: str, port: int
) -> list[tuple[str, str]]:
    """Return symbols offered by the integration's PLC symbol selector."""
    import pyads

    with pyads.Connection(ams_net_id, port, ip_address=host) as plc:
        return get_supported_symbols(plc, pyads)