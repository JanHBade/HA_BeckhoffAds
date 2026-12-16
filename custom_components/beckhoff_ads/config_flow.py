"""Config flow for the Beckhoff ADS integration."""

import pyads
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import CONF_AMS_NET_ID, CONF_SYMBOLS, DEFAULT_ADS_PORT, DOMAIN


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
            except Exception:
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
        """Let the user choose scalar PLC symbols to expose as sensors."""
        errors = {}
        if user_input is not None:
            selected_symbols = user_input.get(CONF_SYMBOLS, [])
            if not selected_symbols:
                errors["base"] = "no_symbols_selected"
            else:
                symbols = {
                    name: self._available_symbols[name]
                    for name in selected_symbols
                    if name in self._available_symbols
                }
                return self.async_create_entry(
                    title=f"Beckhoff ADS ({self._config_data[CONF_HOST]})",
                    data={**self._config_data, CONF_SYMBOLS: symbols},
                )

        options = [
            {"value": name, "label": f"{name} ({plc_type})"}
            for name, plc_type in self._available_symbols.items()
        ]
        schema = vol.Schema(
            {
                vol.Required(CONF_SYMBOLS): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=options,
                        multiple=True,
                        mode=selector.SelectSelectorMode.DROPDOWN,
                    )
                )
            }
        )
        return self.async_show_form(
            step_id="symbols", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        """Return the options flow handler."""
        return BeckhoffAdsOptionsFlow(config_entry)


class BeckhoffAdsOptionsFlow(config_entries.OptionsFlow):
    """Handle options for an existing Beckhoff ADS target."""

    def __init__(self, config_entry):
        """Initialize the options flow."""
        self.config_entry = config_entry

    async def async_step_init(self, user_input=None):
        """Allow editing the target connection settings."""
        errors = {}
        if user_input is not None:
            try:
                await self.hass.async_add_executor_job(
                    _test_connection,
                    user_input[CONF_HOST],
                    user_input[CONF_AMS_NET_ID],
                    user_input[CONF_PORT],
                )
            except Exception:
                errors["base"] = "cannot_connect"
            else:
                return self.async_create_entry(title="", data=user_input)

        schema = vol.Schema(
            {
                vol.Required(
                    CONF_HOST,
                    default=self.config_entry.data[CONF_HOST],
                ): str,
                vol.Required(
                    CONF_AMS_NET_ID,
                    default=self.config_entry.data[CONF_AMS_NET_ID],
                ): str,
                vol.Required(
                    CONF_PORT,
                    default=self.config_entry.data[CONF_PORT],
                ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
            }
        )
        return self.async_show_form(
            step_id="init", data_schema=schema, errors=errors
        )


def _test_connection(host: str, ams_net_id: str, port: int) -> None:
    """Open an ADS connection and query the target device information."""
    with pyads.Connection(ams_net_id, port, ip_address=host) as plc:
        plc.read_device_info()


def _get_supported_symbols(
    host: str, ams_net_id: str, port: int
) -> list[tuple[str, str]]:
    """Return supported scalar symbols and their PLC types from the target."""
    supported_types = {
        "BOOL",
        "BYTE",
        "SINT",
        "USINT",
        "WORD",
        "INT",
        "UINT",
        "DWORD",
        "DINT",
        "UDINT",
        "LWORD",
        "LINT",
        "ULINT",
        "REAL",
        "LREAL",
        "STRING",
        "WSTRING",
    }
    with pyads.Connection(ams_net_id, port, ip_address=host) as plc:
        symbols = plc.get_all_symbols()

    result = []
    for symbol in symbols:
        plc_type = symbol.symbol_type.rsplit(".", 1)[-1].upper()
        if (
            symbol.name
            and (
                plc_type in supported_types
                or plc_type.startswith(("STRING(", "WSTRING("))
            )
        ):
            result.append((symbol.name, symbol.symbol_type))
    return result