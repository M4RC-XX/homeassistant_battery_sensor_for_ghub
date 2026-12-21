"""Config flow and options flow for Battery Sensor for G Hub."""

from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.core import callback

from .client import async_validate_connection
from .const import (
    CONF_ENABLE_HTTP_FALLBACK,
    CONF_HOST,
    CONF_HTTP_PORT,
    CONF_POLL_INTERVAL,
    CONF_WS_PORT,
    DEFAULT_ENABLE_HTTP_FALLBACK,
    DEFAULT_HTTP_PORT,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_WS_PORT,
    DOMAIN,
    MAX_POLL_INTERVAL,
    MIN_POLL_INTERVAL,
)

_HOST_RE = re.compile(r"^[A-Za-z0-9.\-:]+$")


def _normalize_host(raw_host: str) -> str | None:
    """Validate and normalize an IP address or hostname."""
    host = raw_host.strip()
    if not host or "://" in host or "/" in host or not _HOST_RE.fullmatch(host):
        return None
    return host


class GHubConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Battery Sensor for G Hub."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> GHubOptionsFlow:
        """Return the options flow handler."""
        return GHubOptionsFlow()

    async def async_step_user(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle the initial configuration step."""
        errors: dict[str, str] = {}
        suggested_host = ""

        if user_input is not None:
            suggested_host = str(user_input.get(CONF_HOST, ""))
            host = _normalize_host(suggested_host)
            if host is None:
                errors[CONF_HOST] = "invalid_host"
            else:
                await self.async_set_unique_id(host.lower())
                self._abort_if_unique_id_configured()

                if await async_validate_connection(self.hass, host):
                    return self.async_create_entry(
                        title=f"G Hub ({host})",
                        data={CONF_HOST: host},
                    )
                errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=suggested_host): str,
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Handle reconfiguration of host without deleting the integration."""
        reconfigure_entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        current_host = str(reconfigure_entry.data.get(CONF_HOST, ""))

        if user_input is not None:
            current_host = str(user_input.get(CONF_HOST, ""))
            host = _normalize_host(current_host)
            if host is None:
                errors[CONF_HOST] = "invalid_host"
            else:
                for other in self._async_current_entries():
                    if other.entry_id == reconfigure_entry.entry_id:
                        continue
                    other_host = str(other.data.get(CONF_HOST, "")).lower()
                    if other.unique_id == host.lower() or other_host == host.lower():
                        return self.async_abort(reason="already_configured")

                ws_port = reconfigure_entry.options.get(CONF_WS_PORT, DEFAULT_WS_PORT)
                http_port = reconfigure_entry.options.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT)
                enable_http = reconfigure_entry.options.get(
                    CONF_ENABLE_HTTP_FALLBACK,
                    DEFAULT_ENABLE_HTTP_FALLBACK,
                )

                if await async_validate_connection(
                    self.hass,
                    host,
                    ws_port=ws_port,
                    http_port=http_port,
                    enable_http_fallback=enable_http,
                ):
                    return self.async_update_reload_and_abort(
                        reconfigure_entry,
                        unique_id=host.lower(),
                        title=f"G Hub ({host})",
                        data_updates={CONF_HOST: host},
                    )
                errors["base"] = "cannot_connect"

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_HOST, default=current_host): str,
                }
            ),
            errors=errors,
        )


class GHubOptionsFlow(OptionsFlowWithReload):
    """Handle optional settings with automatic config entry reload."""

    async def async_step_init(
        self,
        user_input: dict[str, Any] | None = None,
    ) -> ConfigFlowResult:
        """Manage integration options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_WS_PORT,
                        default=options.get(CONF_WS_PORT, DEFAULT_WS_PORT),
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                    vol.Required(
                        CONF_HTTP_PORT,
                        default=options.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT),
                    ): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
                    vol.Required(
                        CONF_POLL_INTERVAL,
                        default=options.get(CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL),
                    ): vol.All(
                        vol.Coerce(int),
                        vol.Range(min=MIN_POLL_INTERVAL, max=MAX_POLL_INTERVAL),
                    ),
                    vol.Required(
                        CONF_ENABLE_HTTP_FALLBACK,
                        default=options.get(
                            CONF_ENABLE_HTTP_FALLBACK,
                            DEFAULT_ENABLE_HTTP_FALLBACK,
                        ),
                    ): bool,
                }
            ),
        )
