"""Binary sensor platform for Battery Sensor for G Hub."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import GHubConfigEntry
from .client import GHubRuntimeData
from .const import SIGNAL_NEW_DEVICE
from .entity import GHubBaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GHubConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up G Hub binary sensor entities from a config entry."""
    runtime_data = entry.runtime_data
    known_charging_devices: set[str] = set()
    devices_to_add: list[GHubChargingBinarySensor] = []

    entity_reg = er.async_get(hass)
    device_reg = dr.async_get(hass)
    prefix = f"ghub_{entry.entry_id}_"

    for entity_entry in er.async_entries_for_config_entry(entity_reg, entry.entry_id):
        if entity_entry.domain != "binary_sensor" or not entity_entry.unique_id.startswith(prefix):
            continue
        remainder = entity_entry.unique_id.removeprefix(prefix)
        if "_" not in remainder:
            continue
        device_id, sensor_type = remainder.rsplit("_", 1)
        if not device_id:
            continue

        device_name = f"Logitech {device_id}"
        if entity_entry.device_id:
            device = device_reg.async_get(entity_entry.device_id)
            if device and device.name:
                device_name = device.name

        if sensor_type == "charging" and device_id not in known_charging_devices:
            known_charging_devices.add(device_id)
            devices_to_add.append(
                GHubChargingBinarySensor(runtime_data, entry.entry_id, device_id, device_name, {})
            )

    if devices_to_add:
        async_add_entities(devices_to_add)

    @callback
    def async_add_binary_sensor(payload: dict[str, Any]) -> None:
        entry_id = payload.get("entry_id", entry.entry_id)
        device_id = payload.get("deviceId")
        if not device_id:
            return
        device_name = payload.get("device_name", f"Logitech {device_id}")

        if device_id not in known_charging_devices:
            known_charging_devices.add(device_id)
            async_add_entities(
                [GHubChargingBinarySensor(runtime_data, entry_id, device_id, device_name, payload)]
            )

    entry.async_on_unload(
        async_dispatcher_connect(
            hass,
            SIGNAL_NEW_DEVICE.format(entry_id=entry.entry_id),
            async_add_binary_sensor,
        )
    )


class GHubChargingBinarySensor(GHubBaseEntity, BinarySensorEntity, RestoreEntity):
    """Representation of a Logitech G Hub battery charging binary sensor."""

    _attr_device_class = BinarySensorDeviceClass.BATTERY_CHARGING
    _attr_translation_key = "charging"

    def __init__(
        self,
        runtime_data: GHubRuntimeData,
        entry_id: str,
        device_id: str,
        device_name: str,
        initial_payload: dict[str, Any],
    ) -> None:
        """Initialize the charging binary sensor."""
        super().__init__(runtime_data, entry_id, device_id, device_name)
        self._attr_unique_id = f"ghub_{entry_id}_{device_id}_charging"
        self._attr_is_on: bool | None = None
        self._update_state(initial_payload)

    async def async_added_to_hass(self) -> None:
        """Restore last charging state only if no live value is set yet."""
        await super().async_added_to_hass()

        if self._attr_is_on is None:
            last_state = await self.async_get_last_state()
            if (
                self._attr_is_on is None
                and last_state is not None
                and last_state.state in (STATE_ON, STATE_OFF)
            ):
                self._attr_is_on = last_state.state == STATE_ON

    def _update_state(self, payload: dict[str, Any]) -> None:
        """Update charging status from payload."""
        if "charging" in payload and payload["charging"] is not None:
            self._attr_is_on = bool(payload["charging"])
