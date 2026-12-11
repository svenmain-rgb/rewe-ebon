"""Langzeitstatistiken (externe Statistiken) aus den Bons erzeugen.

Jeder Bon wird zu seiner Einkaufsstunde als Summenzuwachs eingetragen. Dadurch zeigt die
Statistik-Karte mit `period: month` und `stat_types: [change]` echte Monatsausgaben, auch
für nachträglich importierte, alte Bons.

IDs: rewe_ebon:gesamt, rewe_ebon:kategorie_<slug>, rewe_ebon:person_<slug>
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    list_statistic_ids,
)
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .categories import slugify
from .const import DOMAIN

try:  # ab HA 2025.10
    from homeassistant.components.recorder.models import StatisticMeanType
except ImportError:  # pragma: no cover - ältere HA-Versionen
    StatisticMeanType = None  # type: ignore[assignment,misc]

if TYPE_CHECKING:
    from .coordinator import EbonCoordinator

_LOGGER = logging.getLogger(__name__)

CURRENCY = "EUR"


def statistic_id(kind: str, name: str | None = None) -> str:
    """ID einer externen Statistik."""
    return f"{DOMAIN}:{kind}" if name is None else f"{DOMAIN}:{kind}_{slugify(name)}"


def _metadata(stat_id: str, name: str) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "source": DOMAIN,
        "statistic_id": stat_id,
        "name": name,
        "unit_of_measurement": CURRENCY,
        "has_sum": True,
    }
    if StatisticMeanType is not None:
        meta["mean_type"] = StatisticMeanType.NONE
        meta["unit_class"] = None
    else:
        meta["has_mean"] = False
    return meta


def _existing_ids(hass: HomeAssistant) -> list[str]:
    return [
        row["statistic_id"]
        for row in list_statistic_ids(hass)
        if row["statistic_id"].startswith(f"{DOMAIN}:")
    ]


def _hour(timestamp: str) -> datetime:
    local = datetime.fromisoformat(timestamp)
    if local.tzinfo is None:
        local = local.replace(tzinfo=dt_util.get_default_time_zone())
    return dt_util.as_utc(local).replace(minute=0, second=0, microsecond=0)


async def async_push_statistics(
    hass: HomeAssistant, coordinator: EbonCoordinator, clear: bool = False
) -> None:
    """Alle Statistiken komplett neu schreiben (Datenmenge ist klein).

    clear=True löscht vorher alle Werte, nötig wenn Bons entfernt wurden.
    """
    if clear:
        instance = get_instance(hass)
        ids = await instance.async_add_executor_job(_existing_ids, hass)
        if ids:
            instance.async_clear_statistics(ids)
    if not coordinator.receipts:
        return

    series: dict[str, dict[datetime, float]] = defaultdict(lambda: defaultdict(float))
    names: dict[str, str] = {statistic_id("gesamt"): "REWE Ausgaben gesamt"}
    hours: set[datetime] = set()

    for receipt in coordinator.receipts.values():
        hour = _hour(receipt["timestamp"])
        hours.add(hour)
        series[statistic_id("gesamt")][hour] += receipt["total"]
        if coordinator.persons_map:
            person = receipt.get("person") or coordinator.default_person
            pid = statistic_id("person", person)
            names[pid] = f"REWE Ausgaben {person}"
            series[pid][hour] += receipt["total"]
        for cat, value in coordinator.receipt_breakdown(receipt).items():
            cid = statistic_id("kategorie", cat)
            names[cid] = f"REWE {cat}"
            series[cid][hour] += value

    # Auch alle konfigurierten Kategorien/Personen anlegen, damit Karten nie ins Leere zeigen
    for cat in coordinator.categorizer.categories:
        names.setdefault(statistic_id("kategorie", cat), f"REWE {cat}")
    for person in coordinator.persons:
        names.setdefault(statistic_id("person", person), f"REWE Ausgaben {person}")

    ordered = sorted(hours)
    # Nullpunkt eine Stunde vor dem ersten Bon, damit der erste Monat korrekt zählt
    start = ordered[0] - timedelta(hours=1)
    for stat_id, name in names.items():
        values = series.get(stat_id, {})
        running = 0.0
        rows = [{"start": start, "state": 0.0, "sum": 0.0}]
        for hour in ordered:
            running += values.get(hour, 0.0)
            rows.append({"start": hour, "state": round(running, 2), "sum": round(running, 2)})
        async_add_external_statistics(hass, _metadata(stat_id, name), rows)
    _LOGGER.debug("%s Statistiken mit je %s Werten geschrieben", len(names), len(rows))
