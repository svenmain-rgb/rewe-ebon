"""Konstanten für die REWE-eBon-Integration."""

from __future__ import annotations

DOMAIN = "rewe_ebon"

CONF_IMAP_SERVER = "imap_server"
CONF_IMAP_PORT = "imap_port"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_FOLDER = "folder"
CONF_PERSONS = "persons"
CONF_DEFAULT_PERSON = "default_person"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_PORT = 993
DEFAULT_FOLDER = "INBOX"
DEFAULT_SCAN_INTERVAL = 15  # Minuten
DEFAULT_PERSON = "Unbekannt"

STORAGE_KEY = DOMAIN
STORAGE_VERSION = 1

# Datei in /config, mit der eigene Kategorie-Regeln ergänzt werden können
USER_RULES_FILE = "rewe_ebon_kategorien.yaml"
# Ordner in /config für den manuellen Import alter Bons (PDF)
IMPORT_DIR = "rewe_ebon_import"

CATEGORY_DISCOUNT = "Rabatte"
CATEGORY_DEPOSIT = "Pfand"
CATEGORY_OTHER = "Sonstiges"

SERVICE_REFRESH = "abrufen"
SERVICE_RECATEGORIZE = "neu_kategorisieren"
SERVICE_IMPORT_FOLDER = "ordner_importieren"
SERVICE_DELETE_RECEIPT = "bon_loeschen"
SERVICE_ASSIGN_PRODUCT = "produkt_zuordnen"

HISTORY_MONTHS = 13
