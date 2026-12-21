"""Diagnostics support for Battery Sensor for G Hub."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import GHubConfigEntry
from .const import CONF_HOST

TO_REDACT = {CONF_HOST, "serial_number", "serialNumber"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: GHubConfigEntry,
) -> dict[str, Any]:
    """Return diagnostics for a config entry with sensitive fields redacted."""
    runtime_data = entry.runtime_data

    return {
        "entry": {
            "entry_id": entry.entry_id,
            "version": entry.version,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "connection": {
            "mode": runtime_data.connection_mode,
            "connected": runtime_data.connected,
            "last_error": runtime_data.last_error,
            "last_update": runtime_data.last_update,
        },
        "devices": {
            device_id: async_redact_data(asdict(info), TO_REDACT)
            for device_id, info in runtime_data.devices.items()
        },
        "last_payloads": async_redact_data(runtime_data.last_payloads, TO_REDACT),
    }
