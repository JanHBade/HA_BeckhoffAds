"""Sensors for selected Beckhoff ADS symbols."""

from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.components.sensor import SensorEntity

from .const import CONF_SYMBOLS, DOMAIN
from .coordinator import BeckhoffAdsCoordinator


def _icon_for_plc_type(plc_type: str) -> str:
    """Return a sensible default icon for a PLC scalar type."""
    type_name = plc_type.rsplit(".", 1)[-1].upper()
    if type_name == "BOOL":
        return "mdi:led-off"
    if type_name in {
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
    }:
        return "mdi:counter"
    if type_name in {"REAL", "LREAL"}:
        return "mdi:gauge"
    if type_name.startswith(("STRING", "WSTRING")):
        return "mdi:form-textbox"
    return "mdi:variable"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors for the selected PLC symbols."""
    coordinator: BeckhoffAdsCoordinator = hass.data[DOMAIN][entry.entry_id]
    symbols = entry.options.get(CONF_SYMBOLS, entry.data[CONF_SYMBOLS])
    async_add_entities(
        BeckhoffAdsSensor(coordinator, entry, name, plc_type)
        for name, plc_type in symbols.items()
        if plc_type.rsplit(".", 1)[-1].upper() != "BOOL"
        and name not in coordinator.writable_symbols
    )


class BeckhoffAdsSensor(CoordinatorEntity[BeckhoffAdsCoordinator], SensorEntity):
    """Expose one PLC symbol as a Home Assistant sensor."""

    def __init__(
        self,
        coordinator: BeckhoffAdsCoordinator,
        entry: ConfigEntry,
        symbol_name: str,
        plc_type: str,
    ) -> None:
        """Initialize the sensor identity and metadata."""
        super().__init__(coordinator)
        self._symbol_name = symbol_name
        self._attr_unique_id = f"{entry.unique_id}_{symbol_name}"
        self._attr_name = symbol_name
        self._attr_icon = _icon_for_plc_type(plc_type)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            manufacturer="Beckhoff",
            name=f"Beckhoff ADS ({entry.data[CONF_HOST]})",
        )
        self._attr_extra_state_attributes = {"plc_type": plc_type}

    @property
    def native_value(self) -> Any:
        """Return the latest scalar PLC value."""
        value = self.coordinator.data.get(self._symbol_name)
        if isinstance(value, (bool, int, float, str)):
            return value
        return None