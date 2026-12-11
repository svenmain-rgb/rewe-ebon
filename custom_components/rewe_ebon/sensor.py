"""Sensoren der REWE-eBon-Integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .categories import slugify
from .const import DOMAIN
from .coordinator import EbonCoordinator
from .statistics import statistic_id

CURRENCY = "EUR"


@dataclass(frozen=True, kw_only=True)
class EbonSensorDescription(SensorEntityDescription):
    """Beschreibung eines festen Sensors."""

    value_fn: Callable[[dict[str, Any]], Any]
    attr_fn: Callable[[dict[str, Any]], dict[str, Any]] | None = None
    money: bool = True


def _last_attrs(data: dict[str, Any]) -> dict[str, Any]:
    last = data.get("last_receipt")
    if not last:
        return {}
    return {
        "zeitpunkt": last["timestamp"],
        "person": last.get("person"),
        "markt": last.get("store_name"),
        "adresse": last.get("address"),
        "markt_nr": last.get("market"),
        "bon_id": last["id"],
        "zahlung": last.get("payment"),
        "artikel": [
            {
                "name": i["name"],
                "preis": i["price"],
                "menge": i.get("amount"),
                "einheit": i.get("unit"),
                "kategorie": i["category"],
            }
            for i in last["items"]
        ],
    }


FIXED_SENSORS: tuple[EbonSensorDescription, ...] = (
    EbonSensorDescription(
        key="ausgaben_monat",
        name="Ausgaben diesen Monat",
        icon="mdi:cart",
        value_fn=lambda d: d["current"]["total"],
        attr_fn=lambda d: {
            "monat": d["current_month"],
            "einkaeufe": d["current"]["count"],
            "kategorien": dict(
                sorted(d["current"]["categories"].items(), key=lambda kv: -kv[1])
            ),
            "personen": d["current"]["persons"],
            "statistik_id": statistic_id("gesamt"),
        },
    ),
    EbonSensorDescription(
        key="ausgaben_vormonat",
        name="Ausgaben letzter Monat",
        icon="mdi:cart-arrow-down",
        value_fn=lambda d: d["previous"]["total"],
        attr_fn=lambda d: {
            "monat": d["previous_month"],
            "einkaeufe": d["previous"]["count"],
            "kategorien": dict(
                sorted(d["previous"]["categories"].items(), key=lambda kv: -kv[1])
            ),
            "personen": d["previous"]["persons"],
        },
    ),
    EbonSensorDescription(
        key="ausgaben_jahr",
        name="Ausgaben dieses Jahr",
        icon="mdi:calendar-range",
        value_fn=lambda d: d["year_total"],
    ),
    EbonSensorDescription(
        key="durchschnitt_monat",
        name="Durchschnitt pro Monat",
        icon="mdi:chart-line",
        value_fn=lambda d: d["average_12"],
        attr_fn=lambda d: {"hinweis": "Abgeschlossene Monate der letzten 12 Monate"},
    ),
    EbonSensorDescription(
        key="einkaeufe_monat",
        name="Einkäufe diesen Monat",
        icon="mdi:receipt-text",
        money=False,
        native_unit_of_measurement="Bons",
        value_fn=lambda d: d["current"]["count"],
    ),
    EbonSensorDescription(
        key="letzter_einkauf",
        name="Letzter Einkauf",
        icon="mdi:receipt-text-check",
        value_fn=lambda d: d["last_receipt"]["total"] if d.get("last_receipt") else None,
        attr_fn=_last_attrs,
    ),
    EbonSensorDescription(
        key="monatsuebersicht",
        name="Monatsübersicht",
        icon="mdi:table-large",
        money=False,
        native_unit_of_measurement="Bons",
        value_fn=lambda d: d["receipt_count"],
        attr_fn=lambda d: {"monate": d["history"], "top_produkte": d["top_products"]},
    ),
    EbonSensorDescription(
        key="unkategorisiert",
        name="Nicht zugeordnete Produkte",
        icon="mdi:help-box-multiple",
        money=False,
        native_unit_of_measurement="Produkte",
        value_fn=lambda d: len(d["uncategorized"]),
        attr_fn=lambda d: {"produkte": d["uncategorized"][:50]},
    ),
)

# Große Attribute nicht in die Verlaufsdatenbank schreiben
LARGE_ATTRS = frozenset(
    {"kategorien", "personen", "artikel", "monate", "top_produkte", "produkte"}
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Sensoren anlegen; neue Kategorien/Personen kommen später automatisch dazu."""
    coordinator: EbonCoordinator = entry.runtime_data
    async_add_entities(EbonSensor(coordinator, desc) for desc in FIXED_SENSORS)

    known: set[str] = set()

    @callback
    def _add_dynamic() -> None:
        new: list[SensorEntity] = []
        data = coordinator.data or {}
        cats = list(coordinator.categorizer.categories)
        cats += [c for c in data.get("current", {}).get("categories", {}) if c not in cats]
        for cat in cats:
            key = f"kategorie_{slugify(cat)}"
            if key not in known:
                known.add(key)
                new.append(EbonGroupSensor(coordinator, "categories", cat, key))
        for person in coordinator.persons:
            key = f"person_{slugify(person)}"
            if key not in known:
                known.add(key)
                new.append(EbonGroupSensor(coordinator, "persons", person, key))
        if new:
            async_add_entities(new)

    _add_dynamic()
    entry.async_on_unload(coordinator.async_add_listener(_add_dynamic))


class _Base(CoordinatorEntity[EbonCoordinator], SensorEntity):
    _attr_has_entity_name = True
    _unrecorded_attributes = LARGE_ATTRS

    def __init__(self, coordinator: EbonCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        # Feste, vorhersagbare Entity-IDs für das Dashboard: sensor.rewe_<key>
        self.entity_id = f"sensor.rewe_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="REWE",
            manufacturer="REWE eBon",
            model="Kassenbon-Auswertung",
            entry_type=DeviceEntryType.SERVICE,
        )


class EbonSensor(_Base):
    """Fester Sensor (Monat, Vormonat, letzter Bon …)."""

    entity_description: EbonSensorDescription

    def __init__(self, coordinator: EbonCoordinator, desc: EbonSensorDescription) -> None:
        super().__init__(coordinator, desc.key)
        self.entity_description = desc
        if desc.money:
            self._attr_device_class = SensorDeviceClass.MONETARY
            self._attr_native_unit_of_measurement = CURRENCY
            self._attr_suggested_display_precision = 2

    @property
    def native_value(self) -> Any:
        if not self.coordinator.data:
            return None
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not self.coordinator.data or not self.entity_description.attr_fn:
            return None
        return self.entity_description.attr_fn(self.coordinator.data)


class EbonGroupSensor(_Base):
    """Ausgaben einer Kategorie bzw. Person im aktuellen Monat."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = CURRENCY
    _attr_suggested_display_precision = 2

    def __init__(self, coordinator: EbonCoordinator, group: str, label: str, key: str) -> None:
        super().__init__(coordinator, key)
        self._group = group
        self._label = label
        self._attr_name = label if group == "categories" else f"Ausgaben {label}"
        self._attr_icon = "mdi:tag" if group == "categories" else "mdi:account-cash"
        kind = "kategorie" if group == "categories" else "person"
        self._stat_id = statistic_id(kind, label)

    @property
    def native_value(self) -> float | None:
        if not self.coordinator.data:
            return None
        return round(self.coordinator.data["current"][self._group].get(self._label, 0.0), 2)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not self.coordinator.data:
            return None
        data = self.coordinator.data
        total = data["current"]["total"]
        value = data["current"][self._group].get(self._label, 0.0)
        return {
            "vormonat": round(data["previous"][self._group].get(self._label, 0.0), 2),
            "anteil_prozent": round(100 * value / total, 1) if total else 0,
            "statistik_id": self._stat_id,
        }
