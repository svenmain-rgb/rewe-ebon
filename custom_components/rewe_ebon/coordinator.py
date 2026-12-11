"""Coordinator: Mails abrufen, Bons speichern, Monatswerte berechnen."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
import logging
from pathlib import Path
from typing import Any

import yaml

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .categories import Categorizer, load_categorizer
from .const import (
    CATEGORY_OTHER,
    CONF_DEFAULT_PERSON,
    CONF_FOLDER,
    CONF_IMAP_PORT,
    CONF_IMAP_SERVER,
    CONF_PASSWORD,
    CONF_PERSONS,
    CONF_SCAN_INTERVAL,
    CONF_USERNAME,
    DEFAULT_FOLDER,
    DEFAULT_PERSON,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    HISTORY_MONTHS,
    IMPORT_DIR,
    STORAGE_KEY,
    STORAGE_VERSION,
    USER_RULES_FILE,
)
from .mail import MailAuthError, MailConnectionError, fetch_new_mails
from .parser import EbonParseError, Receipt, parse_pdf
from .statistics import async_push_statistics

_LOGGER = logging.getLogger(__name__)


def parse_persons(text: str | None) -> dict[str, str]:
    """'adresse = Name' je Zeile in ein dict umwandeln."""
    persons: dict[str, str] = {}
    for line in (text or "").replace(",", "\n").splitlines():
        if "=" not in line:
            continue
        addr, name = line.split("=", 1)
        if addr.strip() and name.strip():
            persons[addr.strip().lower()] = name.strip()
    return persons


class EbonCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Hält alle Bons und die daraus berechneten Werte."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        minutes = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(minutes=minutes),
        )
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{STORAGE_KEY}.{entry.entry_id}"
        )
        self.receipts: dict[str, dict[str, Any]] = {}
        self._last_uid = 0
        self._uid_validity: int | None = None
        self.categorizer: Categorizer = load_categorizer(None)
        self._rules_config: dict | None = None
        # Über die Aktion rewe_ebon.produkt_zuordnen in der Oberfläche gesetzte Zuordnungen
        self.manual_products: dict[str, str] = {}
        # Zustand der Seite "Produkte zuordnen"
        self.ui_product: str | None = None
        self.ui_category: str | None = None
        self.ui_new_category: str = ""
        self.persons_map: dict[str, str] = {}
        self.default_person: str = DEFAULT_PERSON

    # ------------------------------------------------------------------ Setup

    async def async_load(self) -> None:
        """Gespeicherte Bons und Regeln laden."""
        stored = await self._store.async_load() or {}
        self.receipts = stored.get("receipts", {})
        self._last_uid = stored.get("last_uid", 0)
        self._uid_validity = stored.get("uid_validity")
        self.manual_products = stored.get("manual_products", {})
        await self.async_reload_rules()
        self._load_options()

    def _load_options(self) -> None:
        opts = self.config_entry.options
        self.persons_map = parse_persons(opts.get(CONF_PERSONS))
        self.default_person = opts.get(CONF_DEFAULT_PERSON) or DEFAULT_PERSON

    async def async_reload_rules(self) -> None:
        """Eigene Kategorie-Regeln aus /config/rewe_ebon_kategorien.yaml laden."""
        path = Path(self.hass.config.path(USER_RULES_FILE))

        def _read() -> dict | None:
            if not path.exists():
                return None
            with path.open(encoding="utf-8") as fh:
                return yaml.safe_load(fh) or {}

        try:
            config = await self.hass.async_add_executor_job(_read)
        except (OSError, yaml.YAMLError) as err:
            _LOGGER.error("%s konnte nicht gelesen werden: %s", USER_RULES_FILE, err)
            config = None
        self._rules_config = config
        self._build_categorizer()

    def _build_categorizer(self) -> None:
        self.categorizer = load_categorizer(self._rules_config, self.manual_products)

    async def async_assign_product(self, product: str, category: str) -> None:
        """Produkt dauerhaft einer Kategorie zuordnen (wirkt auch auf alte Bons)."""
        product = product.strip()
        if category.strip():
            self.manual_products[product] = category.strip()
        else:
            self.manual_products.pop(product, None)
        self._build_categorizer()
        await self.async_refresh_derived(clear=True)

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "receipts": self.receipts,
                "last_uid": self._last_uid,
                "uid_validity": self._uid_validity,
                "manual_products": self.manual_products,
            }
        )

    # ------------------------------------------------------------------ Abruf

    def _person_for(self, sender: str | None) -> str:
        if sender and sender.lower() in self.persons_map:
            return self.persons_map[sender.lower()]
        return self.default_person

    @staticmethod
    def _parse(pdf: bytes, source: str, fallback: datetime | None) -> Receipt | None:
        """PDF parsen (läuft im Executor)."""
        try:
            return parse_pdf(pdf, fallback)
        except EbonParseError as err:
            _LOGGER.warning("Bon aus %s übersprungen: %s", source, err)
        except Exception:  # noqa: BLE001 - kaputte PDFs sollen den Abruf nicht stoppen
            _LOGGER.exception("PDF aus %s konnte nicht gelesen werden", source)
        return None

    async def _async_add_pdf(self, pdf: bytes, person: str, source: str,
                             fallback: datetime | None) -> bool:
        """PDF parsen und speichern. True wenn der Bon neu ist."""
        receipt = await self.hass.async_add_executor_job(self._parse, pdf, source, fallback)
        if receipt is None:
            return False
        if receipt.id in self.receipts:
            _LOGGER.debug("Bon %s ist schon bekannt", receipt.id)
            return False
        receipt.person = person
        receipt.source = source
        self.receipts[receipt.id] = receipt.as_dict()
        _LOGGER.info("Neuer Bon %s: %.2f EUR (%s)", receipt.id, receipt.total, person)
        return True

    async def _async_fetch_mail(self) -> int:
        data = self.config_entry.data
        try:
            mails, max_uid, validity = await self.hass.async_add_executor_job(
                fetch_new_mails,
                data[CONF_IMAP_SERVER],
                data.get(CONF_IMAP_PORT, DEFAULT_PORT),
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                data.get(CONF_FOLDER, DEFAULT_FOLDER),
                self._last_uid,
                self._uid_validity,
            )
        except MailAuthError as err:
            raise ConfigEntryAuthFailed(f"Login am Postfach fehlgeschlagen: {err}") from err
        except (MailConnectionError, OSError, TimeoutError) as err:
            raise UpdateFailed(f"Postfach nicht erreichbar: {err}") from err

        new = 0
        for mail in mails:
            person = self._person_for(mail.sender)
            for pdf in mail.pdfs:
                if await self._async_add_pdf(pdf, person, f"mail:{mail.sender}", mail.date):
                    new += 1
        self._last_uid = max_uid
        self._uid_validity = validity
        return new

    async def _async_update_data(self) -> dict[str, Any]:
        new = await self._async_fetch_mail()
        await self._async_save()
        if new or self.data is None:
            await async_push_statistics(self.hass, self)
        return self.compute()

    async def async_import_folder(self, person: str | None) -> int:
        """Alle PDFs aus /config/rewe_ebon_import einlesen (alte Bons nachtragen)."""
        folder = Path(self.hass.config.path(IMPORT_DIR))

        def _read() -> list[tuple[str, bytes, datetime]]:
            folder.mkdir(exist_ok=True)
            return [
                (p.name, p.read_bytes(), datetime.fromtimestamp(p.stat().st_mtime))
                for p in sorted(folder.glob("*.pdf"))
            ]

        count = 0
        for name, pdf, mtime in await self.hass.async_add_executor_job(_read):
            if await self._async_add_pdf(pdf, person or self.default_person,
                                         f"datei:{name}", mtime):
                count += 1
        await self.async_refresh_derived()
        return count

    async def async_delete_receipt(self, receipt_id: str) -> bool:
        """Einen Bon entfernen (z. B. Fehlimport)."""
        if self.receipts.pop(receipt_id, None) is None:
            return False
        await self.async_refresh_derived(clear=True)
        return True

    async def async_refresh_derived(self, clear: bool = False) -> None:
        """Nach Regel- oder Datenänderung alles neu berechnen, ohne Mailabruf."""
        await self._async_save()
        await async_push_statistics(self.hass, self, clear=clear)
        self.async_set_updated_data(self.compute())

    # ------------------------------------------------------------- Auswertung

    @property
    def persons(self) -> list[str]:
        """Alle Personen aus Optionen und vorhandenen Bons."""
        if not self.persons_map:
            return []
        names = [*self.persons_map.values(), self.default_person]
        names += [r.get("person") or self.default_person for r in self.receipts.values()]
        return list(dict.fromkeys(names))

    def categorized_items(self, receipt: dict[str, Any]) -> list[dict[str, Any]]:
        """Positionen eines Bons inklusive Kategorie."""
        items = receipt.get("items", [])
        cats = self.categorizer.categorize_items(items)
        return [{**item, "category": cat} for item, cat in zip(items, cats, strict=True)]

    def receipt_breakdown(self, receipt: dict[str, Any]) -> dict[str, float]:
        """Summe je Kategorie; Abweichung zur Bonsumme landet in Sonstiges."""
        out: dict[str, float] = defaultdict(float)
        for item in self.categorized_items(receipt):
            out[item["category"]] += item["price"]
        diff = round(receipt["total"] - sum(out.values()), 2)
        if abs(diff) >= 0.01:
            out[CATEGORY_OTHER] += diff
        return dict(out)

    def compute(self) -> dict[str, Any]:
        """Alle Werte für die Sensoren berechnen."""
        now = dt_util.now()
        current = f"{now:%Y-%m}"
        prev_date = now.replace(day=1) - timedelta(days=1)
        previous = f"{prev_date:%Y-%m}"

        months: dict[str, dict[str, Any]] = {}
        product_stats: dict[str, dict[str, dict[str, float]]] = defaultdict(dict)
        uncategorized: dict[str, dict[str, float]] = {}
        product_categories: dict[str, str] = {}

        receipts = sorted(self.receipts.values(), key=lambda r: r["timestamp"])
        for receipt in receipts:
            month = receipt["timestamp"][:7]
            person = receipt.get("person") or self.default_person
            entry = months.setdefault(
                month, {"total": 0.0, "count": 0, "categories": defaultdict(float),
                        "persons": defaultdict(float)}
            )
            entry["total"] += receipt["total"]
            entry["count"] += 1
            entry["persons"][person] += receipt["total"]
            for cat, value in self.receipt_breakdown(receipt).items():
                entry["categories"][cat] += value
            for item in self.categorized_items(receipt):
                if item.get("kind") != "artikel":
                    continue
                product_categories[item["name"]] = item["category"]
                qty = item.get("amount") if item.get("unit") == "Stk" and item.get("amount") else 1
                stats = product_stats[month].setdefault(item["name"], {"anzahl": 0, "summe": 0.0})
                stats["anzahl"] += qty
                stats["summe"] += item["price"]
                if item["category"] == CATEGORY_OTHER:
                    unc = uncategorized.setdefault(item["name"], {"anzahl": 0, "summe": 0.0})
                    unc["anzahl"] += qty
                    unc["summe"] += item["price"]

        def _round(entry: dict[str, Any]) -> dict[str, Any]:
            return {
                "total": round(entry["total"], 2),
                "count": entry["count"],
                "categories": {k: round(v, 2) for k, v in entry["categories"].items()},
                "persons": {k: round(v, 2) for k, v in entry["persons"].items()},
            }

        months = {k: _round(v) for k, v in sorted(months.items())}
        empty = {"total": 0.0, "count": 0, "categories": {}, "persons": {}}

        # Die letzten 12 abgeschlossenen Monate (für den Durchschnitt) und die Historie
        month_keys: list[str] = []
        cursor = now.replace(day=1)
        for _ in range(HISTORY_MONTHS):
            month_keys.append(f"{cursor:%Y-%m}")
            cursor = (cursor - timedelta(days=1)).replace(day=1)
        history = [{"monat": key, **months.get(key, empty)} for key in reversed(month_keys)]
        first_month = next(iter(months), current)
        closed = [m for m in month_keys[1:] if m >= first_month]
        average = (
            round(sum(months.get(m, empty)["total"] for m in closed) / len(closed), 2)
            if closed else months.get(current, empty)["total"]  # erster Monat: bisheriger Wert
        )

        top = sorted(product_stats.get(current, {}).items(), key=lambda kv: -kv[1]["summe"])
        last = receipts[-1] if receipts else None

        return {
            "current_month": current,
            "previous_month": previous,
            "months": months,
            "current": months.get(current, empty),
            "previous": months.get(previous, empty),
            "year_total": round(
                sum(v["total"] for k, v in months.items() if k.startswith(f"{now:%Y}")), 2
            ),
            "average_12": average,
            "history": history,
            "top_products": [
                {"name": name, "anzahl": int(s["anzahl"]), "summe": round(s["summe"], 2)}
                for name, s in top[:15]
            ],
            "uncategorized": [
                {"name": name, "anzahl": int(s["anzahl"]), "summe": round(s["summe"], 2)}
                for name, s in sorted(uncategorized.items(), key=lambda kv: -kv[1]["summe"])
            ],
            "last_receipt": (
                {**last, "items": self.categorized_items(last)} if last else None
            ),
            "receipt_count": len(receipts),
            "product_categories": dict(sorted(product_categories.items())),
        }
