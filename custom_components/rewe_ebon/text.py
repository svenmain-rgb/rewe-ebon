"""Freitextfeld für eine neue Kategorie."""

from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import EbonCoordinator
from .entity import EbonEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([NewCategoryText(entry.runtime_data)])


class NewCategoryText(EbonEntity, TextEntity):
    """Wenn ausgefüllt, wird diese Kategorie statt der Auswahl verwendet."""

    _attr_name = "Neue Kategorie"
    _attr_icon = "mdi:tag-plus"
    _attr_native_max = 40

    def __init__(self, coordinator: EbonCoordinator) -> None:
        super().__init__(coordinator, "text", "neue_kategorie")

    @property
    def native_value(self) -> str:
        return self.coordinator.ui_new_category

    async def async_set_value(self, value: str) -> None:
        self.coordinator.ui_new_category = value.strip()
        self.coordinator.async_update_listeners()
