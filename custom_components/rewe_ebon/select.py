"""Auswahlfelder für die Seite "Produkte zuordnen"."""

from __future__ import annotations

from typing import Any

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import CATEGORY_DEPOSIT, CATEGORY_DISCOUNT, CATEGORY_OTHER
from .coordinator import EbonCoordinator
from .entity import EbonEntity

NONE_OPTION = "–"
OPEN_MARK = "❓"  # noch nicht zugeordnet (Sonstiges)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    coordinator: EbonCoordinator = entry.runtime_data
    async_add_entities([ProductSelect(coordinator), CategorySelect(coordinator)])


class ProductSelect(EbonEntity, SelectEntity):
    """Alle Produkte, nicht zugeordnete zuerst."""

    _attr_name = "Produkt"
    _attr_icon = "mdi:basket"

    def __init__(self, coordinator: EbonCoordinator) -> None:
        super().__init__(coordinator, "select", "produkt")

    def _labels(self) -> dict[str, str]:
        """Anzeige-Text -> Produktname. Offene Produkte zuerst und markiert."""
        data = self.coordinator.data or {}
        unassigned = [p["name"] for p in data.get("uncategorized", [])]
        labels: dict[str, str] = {NONE_OPTION: ""}
        for name in unassigned:
            labels[f"{OPEN_MARK} {name}"] = name
        for name, cat in data.get("product_categories", {}).items():
            if name not in unassigned:
                labels[f"{name} ({cat})"] = name
        return labels

    @property
    def options(self) -> list[str]:
        return list(self._labels())

    @property
    def current_option(self) -> str | None:
        product = self.coordinator.ui_product
        for label, name in self._labels().items():
            if name and name == product:
                return label
        return NONE_OPTION

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        data = self.coordinator.data or {}
        product = self.coordinator.ui_product
        return {
            "produkt": product,
            "aktuelle_kategorie": data.get("product_categories", {}).get(product)
            if product else None,
            "nicht_zugeordnet": len(data.get("uncategorized", [])),
        }

    async def async_select_option(self, option: str) -> None:
        coord = self.coordinator
        product = self._labels().get(option) or None
        coord.ui_product = product
        # Kategorie-Auswahl auf die aktuelle Kategorie des Produkts setzen
        current = (coord.data or {}).get("product_categories", {}).get(product)
        coord.ui_category = current if current and current != CATEGORY_OTHER else None
        coord.async_update_listeners()


class CategorySelect(EbonEntity, SelectEntity):
    """Alle Kategorien (ohne Pfand/Rabatte)."""

    _attr_name = "Kategorie"
    _attr_icon = "mdi:tag"

    def __init__(self, coordinator: EbonCoordinator) -> None:
        super().__init__(coordinator, "select", "kategorie")

    @property
    def options(self) -> list[str]:
        cats = [
            c for c in self.coordinator.categorizer.categories
            if c not in (CATEGORY_DEPOSIT, CATEGORY_DISCOUNT)
        ]
        return [NONE_OPTION, *cats]

    @property
    def current_option(self) -> str | None:
        cat = self.coordinator.ui_category
        return cat if cat in self.options else NONE_OPTION

    async def async_select_option(self, option: str) -> None:
        self.coordinator.ui_category = None if option == NONE_OPTION else option
        self.coordinator.async_update_listeners()
