"""Number entities for explicitly writable Beckhoff ADS numeric symbols."""

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_SYMBOLS, DOMAIN
from .coordinator import BeckhoffAdsCoordinator
from .plc_types import number_limits


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up number entities for writable numeric PLC symbols."""
    coordinator: BeckhoffAdsCoordinator = hass.data[DOMAIN][entry.entry_id]
    symbols = entry.options.get(CONF_SYMBOLS, entry.data[CONF_SYMBOLS])
    async_add_entities(
        BeckhoffAdsNumber(coordinator, entry, name, plc_type)
        for name, plc_type in symbols.items()
        if name in coordinator.writable_symbols and number_limits(plc_type) is not None
    )


class BeckhoffAdsNumber(CoordinatorEntity[BeckhoffAdsCoordinator], NumberEntity):
    """Control one numeric PLC symbol through ADS."""

    def __init__(
        self,
        coordinator: BeckhoffAdsCoordinator,
        entry: ConfigEntry,
        symbol_name: str,
        plc_type: str,
    ) -> None:
        """Initialize the number identity, bounds, and metadata."""
        super().__init__(coordinator)
        self._symbol_name = symbol_name
        limits = number_limits(plc_type)
        if limits is None:
            raise ValueError(f"Unsupported PLC number type: {plc_type}")
        self._attr_native_min_value, self._attr_native_max_value, self._attr_native_step = limits
        self._attr_native_unit_of_measurement = None
        self._attr_mode = NumberMode.BOX
        self._attr_unique_id = f"{entry.unique_id}_{symbol_name}"
        self._attr_name = symbol_name
        self._attr_icon = "mdi:numeric"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            manufacturer="Beckhoff",
            name=f"Beckhoff ADS ({entry.data[CONF_HOST]})",
        )
        self._attr_extra_state_attributes = {"plc_type": plc_type}

    @property
    def native_value(self) -> float | None:
        """Return the latest numeric PLC value."""
        value = self.coordinator.data.get(self._symbol_name)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return float(value)

    async def async_set_native_value(self, value: float) -> None:
        """Write a validated numeric value to the PLC symbol."""
        await self.coordinator.async_write_symbol(self._symbol_name, value)