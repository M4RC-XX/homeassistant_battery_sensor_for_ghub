"""The Battery Sensor for G Hub integration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .client import GHubClient, GHubRuntimeData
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
)

PLATFORMS: list[Platform] = [Platform.SENSOR, Platform.BINARY_SENSOR]

type GHubConfigEntry = ConfigEntry[GHubRuntimeData]


async def async_setup_entry(hass: HomeAssistant, entry: GHubConfigEntry) -> bool:
    """Set up Battery Sensor for G Hub from a config entry."""
    host: str = entry.data[CONF_HOST]
    ws_port: int = entry.options.get(
        CONF_WS_PORT,
        entry.data.get(CONF_WS_PORT, DEFAULT_WS_PORT),
    )
    http_port: int = entry.options.get(
        CONF_HTTP_PORT,
        entry.data.get(CONF_HTTP_PORT, DEFAULT_HTTP_PORT),
    )
    poll_interval: int = entry.options.get(
        CONF_POLL_INTERVAL,
        DEFAULT_POLL_INTERVAL,
    )
    enable_http_fallback: bool = entry.options.get(
        CONF_ENABLE_HTTP_FALLBACK,
        DEFAULT_ENABLE_HTTP_FALLBACK,
    )

    client = GHubClient(
        hass=hass,
        entry_id=entry.entry_id,
        host=host,
        ws_port=ws_port,
        http_port=http_port,
        poll_interval=poll_interval,
        enable_http_fallback=enable_http_fallback,
    )
    runtime_data = GHubRuntimeData(client=client)
    client.runtime_data = runtime_data
    entry.runtime_data = runtime_data

    # Seed existing entities/devices from registries so WS and HTTP fallback
    # share the exact same canonical device IDs without creating duplicates.
    client.seed_known_devices_from_registries()

    # Forward platform setups BEFORE starting the background listener so initial
    # WebSocket/HTTP payloads are never missed by a startup race condition.
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    entry.async_create_background_task(
        hass,
        client.async_run(),
        name=f"{DOMAIN}_{entry.entry_id}_listener",
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GHubConfigEntry) -> bool:
    """Unload a config entry."""
    await entry.runtime_data.client.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
