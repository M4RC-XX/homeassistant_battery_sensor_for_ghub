"""Shared base entity for Battery Sensor for G Hub."""

from __future__ import annotations

from typing import Any

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .client import GHubRuntimeData
from .const import DOMAIN, SIGNAL_DEVICE_UPDATE


class GHubBaseEntity(Entity):
    """Base entity shared across sensor and binary_sensor platforms."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        runtime_data: GHubRuntimeData,
        entry_id: str,
        device_id: str,
        device_name: str,
    ) -> None:
        """Initialize the base entity."""
        self._runtime_data = runtime_data
        self._entry_id = entry_id
        self._device_id = device_id
        self._fallback_device_name = device_name

    @property
    def device_info(self) -> DeviceInfo:
        """Return typed DeviceInfo preserving existing identifiers for upgrades."""
        info = self._runtime_data.devices.get(self._device_id)
        name = info.name if info else self._fallback_device_name
        device_info = DeviceInfo(
            identifiers={(DOMAIN, self._device_id)},
            name=name,
            manufacturer="Logitech",
        )
        if info:
            if info.model:
                device_info["model"] = info.model
            if info.sw_version:
                device_info["sw_version"] = info.sw_version
            if info.serial_number:
                device_info["serial_number"] = info.serial_number
        return device_info

    async def async_added_to_hass(self) -> None:
        """Subscribe to live device updates via dispatcher."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_DEVICE_UPDATE.format(
                    entry_id=self._entry_id,
                    device_id=self._device_id,
                ),
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self, payload: dict[str, Any]) -> None:
        """Handle an incoming update payload."""
        self._update_state(payload)
        self.async_write_ha_state()

    def _update_state(self, payload: dict[str, Any]) -> None:
        """Update internal entity state from a payload (implemented by subclasses)."""
        raise NotImplementedError
