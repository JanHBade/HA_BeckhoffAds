"""Switches for explicitly writable Beckhoff ADS BOOL symbols."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_SYMBOLS, DOMAIN
from .coordinator import BeckhoffAdsCoordinator
from .plc_types import normalize_plc_type


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up switches for explicitly writable PLC BOOL symbols."""
    coordinator: BeckhoffAdsCoordinator = hass.data[DOMAIN][entry.entry_id]
    symbols = entry.options.get(CONF_SYMBOLS, entry.data[CONF_SYMBOLS])
    async_add_entities(
        BeckhoffAdsSwitch(coordinator, entry, name, plc_type)
        for name, plc_type in symbols.items()
        if normalize_plc_type(plc_type) == "BOOL"
        and name in coordinator.writable_symbols
    )


class BeckhoffAdsSwitch(CoordinatorEntity[BeckhoffAdsCoordinator], SwitchEntity):
    """Control one PLC BOOL symbol through ADS."""

    def __init__(
        self,
        coordinator: BeckhoffAdsCoordinator,
        entry: ConfigEntry,
        symbol_name: str,
        plc_type: str,
    ) -> None:
        """Initialize the switch identity and metadata."""
        super().__init__(coordinator)
        self._symbol_name = symbol_name
        self._attr_unique_id = f"{entry.unique_id}_{symbol_name}"
        self._attr_name = symbol_name
        self._attr_icon = "mdi:toggle-switch"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            manufacturer="Beckhoff",
            name=f"Beckhoff ADS ({entry.data[CONF_HOST]})",
        )
        self._attr_extra_state_attributes = {"plc_type": plc_type}

    @property
    def is_on(self) -> bool | None:
        """Return the latest PLC BOOL value."""
        value = self.coordinator.data.get(self._symbol_name)
        return value if isinstance(value, bool) else None

    async def async_turn_on(self, **kwargs) -> None:
        """Write True to the PLC symbol."""
        await self.coordinator.async_write_symbol(self._symbol_name, True)

    async def async_turn_off(self, **kwargs) -> None:
        """Write False to the PLC symbol."""
        await self.coordinator.async_write_symbol(self._symbol_name, False)