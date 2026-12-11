"""Einrichtungsdialog für REWE eBon."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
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
)
from .mail import MailAuthError, MailConnectionError, test_login

PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _user_schema(defaults: Mapping[str, Any]) -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_IMAP_SERVER, default=defaults.get(CONF_IMAP_SERVER, "")): str,
            vol.Required(CONF_IMAP_PORT, default=defaults.get(CONF_IMAP_PORT, DEFAULT_PORT)): int,
            vol.Required(CONF_USERNAME, default=defaults.get(CONF_USERNAME, "")): str,
            vol.Required(CONF_PASSWORD): PASSWORD,
            vol.Required(CONF_FOLDER, default=defaults.get(CONF_FOLDER, DEFAULT_FOLDER)): str,
        }
    )


class EbonConfigFlow(ConfigFlow, domain=DOMAIN):
    """Postfach-Zugang abfragen."""

    VERSION = 1

    async def _validate(self, data: dict[str, Any]) -> dict[str, str]:
        try:
            await self.hass.async_add_executor_job(
                test_login,
                data[CONF_IMAP_SERVER],
                data[CONF_IMAP_PORT],
                data[CONF_USERNAME],
                data[CONF_PASSWORD],
                data[CONF_FOLDER],
            )
        except MailAuthError:
            return {"base": "invalid_auth"}
        except (MailConnectionError, OSError):
            return {"base": "cannot_connect"}
        return {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            await self.async_set_unique_id(user_input[CONF_USERNAME].lower())
            self._abort_if_unique_id_configured()
            errors = await self._validate(user_input)
            if not errors:
                return self.async_create_entry(
                    title=f"REWE eBon ({user_input[CONF_USERNAME]})",
                    data=user_input,
                    options={
                        CONF_PERSONS: "",
                        CONF_DEFAULT_PERSON: DEFAULT_PERSON,
                        CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL,
                    },
                )
        return self.async_show_form(
            step_id="user", data_schema=_user_schema(user_input or {}), errors=errors
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**entry.data, **user_input}
            errors = await self._validate(data)
            if not errors:
                return self.async_update_reload_and_abort(entry, data=data)
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): PASSWORD}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return EbonOptionsFlow()


class EbonOptionsFlow(OptionsFlow):
    """Personen-Zuordnung und Abrufintervall."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        opts = self.config_entry.options
        schema = vol.Schema(
            {
                vol.Optional(CONF_PERSONS, default=opts.get(CONF_PERSONS, "")): TextSelector(
                    TextSelectorConfig(multiline=True)
                ),
                vol.Required(
                    CONF_DEFAULT_PERSON, default=opts.get(CONF_DEFAULT_PERSON, DEFAULT_PERSON)
                ): str,
                vol.Required(
                    CONF_SCAN_INTERVAL,
                    default=opts.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                ): NumberSelector(
                    NumberSelectorConfig(min=5, max=1440, step=5, mode=NumberSelectorMode.BOX,
                                         unit_of_measurement="min")
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
