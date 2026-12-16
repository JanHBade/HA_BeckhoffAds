"""Binary sensors for selected Beckhoff ADS BOOL symbols."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_SYMBOLS, DOMAIN
from .coordinator import BeckhoffAdsCoordinator


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up binary sensors for selected PLC BOOL symbols."""
    coordinator: BeckhoffAdsCoordinator = hass.data[DOMAIN][entry.entry_id]
    symbols = entry.options.get(CONF_SYMBOLS, entry.data[CONF_SYMBOLS])
    async_add_entities(
        BeckhoffAdsBinarySensor(coordinator, entry, name, plc_type)
        for name, plc_type in symbols.items()
        if plc_type.rsplit(".", 1)[-1].upper() == "BOOL"
        and name not in coordinator.writable_symbols
    )


class BeckhoffAdsBinarySensor(
    CoordinatorEntity[BeckhoffAdsCoordinator], BinarySensorEntity
):
    """Expose one PLC BOOL symbol as a read-only binary sensor."""

    def __init__(
        self,
        coordinator: BeckhoffAdsCoordinator,
        entry: ConfigEntry,
        symbol_name: str,
        plc_type: str,
    ) -> None:
        """Initialize the binary sensor identity and metadata."""
        super().__init__(coordinator)
        self._symbol_name = symbol_name
        self._attr_unique_id = f"{entry.unique_id}_{symbol_name}"
        self._attr_name = symbol_name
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

    @property
    def icon(self) -> str:
        """Show an LED icon matching the PLC BOOL state."""
        return "mdi:led-on" if self.is_on else "mdi:led-off"