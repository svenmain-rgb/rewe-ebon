"""REWE eBon: Kassenbons aus einem Postfach auswerten."""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import ServiceValidationError
import homeassistant.helpers.config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    DOMAIN,
    SERVICE_DELETE_RECEIPT,
    SERVICE_ASSIGN_PRODUCT,
    SERVICE_IMPORT_FOLDER,
    SERVICE_RECATEGORIZE,
    SERVICE_REFRESH,
)
from .coordinator import EbonCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.SELECT, Platform.TEXT, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type EbonConfigEntry = ConfigEntry[EbonCoordinator]


def _coordinators(hass: HomeAssistant) -> list[EbonCoordinator]:
    coords = [
        entry.runtime_data
        for entry in hass.config_entries.async_loaded_entries(DOMAIN)
    ]
    if not coords:
        raise ServiceValidationError("REWE eBon ist nicht eingerichtet")
    return coords


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Dienste registrieren."""

    async def refresh(call: ServiceCall) -> None:
        for coord in _coordinators(hass):
            await coord.async_request_refresh()

    async def recategorize(call: ServiceCall) -> None:
        for coord in _coordinators(hass):
            await coord.async_reload_rules()
            await coord.async_refresh_derived(clear=True)

    async def import_folder(call: ServiceCall) -> ServiceResponse:
        coord = _coordinators(hass)[0]
        count = await coord.async_import_folder(call.data.get("person"))
        return {"importiert": count}

    async def delete_receipt(call: ServiceCall) -> None:
        bon_id = call.data["bon_id"]
        for coord in _coordinators(hass):
            if await coord.async_delete_receipt(bon_id):
                return
        raise ServiceValidationError(f"Bon {bon_id} nicht gefunden")

    async def assign_product(call: ServiceCall) -> None:
        for coord in _coordinators(hass):
            await coord.async_assign_product(call.data["produkt"], call.data.get("kategorie", ""))

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, refresh)
    hass.services.async_register(
        DOMAIN,
        SERVICE_ASSIGN_PRODUCT,
        assign_product,
        schema=vol.Schema(
            {vol.Required("produkt"): cv.string, vol.Optional("kategorie", default=""): cv.string}
        ),
    )
    hass.services.async_register(DOMAIN, SERVICE_RECATEGORIZE, recategorize)
    hass.services.async_register(
        DOMAIN,
        SERVICE_IMPORT_FOLDER,
        import_folder,
        schema=vol.Schema({vol.Optional("person"): cv.string}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DELETE_RECEIPT,
        delete_receipt,
        schema=vol.Schema({vol.Required("bon_id"): cv.string}),
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EbonConfigEntry) -> bool:
    """Integration aus der UI-Konfiguration starten."""
    coordinator = EbonCoordinator(hass, entry)
    await coordinator.async_load()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass: HomeAssistant, entry: EbonConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: EbonConfigEntry) -> bool:
    """Integration entladen."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
