"""Gemeinsame Basis für alle Entitäten der Integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import EbonCoordinator


class EbonEntity(CoordinatorEntity[EbonCoordinator]):
    """Gerät "REWE" mit festen Entity-IDs: <plattform>.rewe_<key>."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: EbonCoordinator, platform: str, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self.entity_id = f"{platform}.rewe_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="REWE",
            manufacturer="REWE eBon",
            model="Kassenbon-Auswertung",
            entry_type=DeviceEntryType.SERVICE,
        )
