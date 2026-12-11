"""Knöpfe: Produkt zuordnen, Postfach abrufen."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import EbonCoordinator
from .entity import EbonEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: EbonCoordinator = entry.runtime_data
    async_add_entities([AssignButton(coordinator), RefreshButton(coordinator)])


class AssignButton(EbonEntity, ButtonEntity):
    """Ordnet das gewählte Produkt der gewählten (oder neuen) Kategorie zu."""

    _attr_name = "Zuordnen"
    _attr_icon = "mdi:check-bold"

    def __init__(self, coordinator: EbonCoordinator) -> None:
        super().__init__(coordinator, "button", "zuordnen")

    async def async_press(self) -> None:
        coord = self.coordinator
        product = coord.ui_product
        category = coord.ui_new_category or coord.ui_category
        if not product:
            raise ServiceValidationError("Bitte zuerst ein Produkt auswählen")
        if not category:
            raise ServiceValidationError("Bitte eine Kategorie wählen oder eine neue eintragen")
        coord.ui_new_category = ""
        coord.ui_product = None
        coord.ui_category = None
        await coord.async_assign_product(product, category)
        # Nächstes nicht zugeordnetes Produkt direkt vorauswählen
        remaining = (coord.data or {}).get("uncategorized", [])
        if remaining:
            coord.ui_product = remaining[0]["name"]
            coord.async_update_listeners()


class RefreshButton(EbonEntity, ButtonEntity):
    """Postfach sofort abrufen."""

    _attr_name = "Postfach abrufen"
    _attr_icon = "mdi:email-sync"

    def __init__(self, coordinator: EbonCoordinator) -> None:
        super().__init__(coordinator, "button", "abrufen")

    async def async_press(self) -> None:
        await self.coordinator.async_request_refresh()
