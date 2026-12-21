"""Sensor platform for Battery Sensor for G Hub."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricPotential,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import GHubConfigEntry
from .client import GHubRuntimeData
from .const import SIGNAL_NEW_DEVICE
from .entity import GHubBaseEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: GHubConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up G Hub sensor entities from a config entry."""
    runtime_data = entry.runtime_data
    known_battery_devices: set[str] = set()
    known_runtime_devices: set[str] = set()
    known_voltage_devices: set[str] = set()
    devices_to_add: list[GHubBaseSensor] = []

    entity_reg = er.async_get(hass)
    device_reg = dr.async_get(hass)
    prefix = f"ghub_{entry.entry_id}_"

    for entity_entry in er.async_entries_for_config_entry(entity_reg, entry.entry_id):
        if entity_entry.domain != "sensor" or not entity_entry.unique_id.startswith(prefix):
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

        if sensor_type == "battery" and device_id not in known_battery_devices:
            known_battery_devices.add(device_id)
            devices_to_add.append(
                GHubBatterySensor(runtime_data, entry.entry_id, device_id, device_name, {})
            )
        elif sensor_type == "runtime" and device_id not in known_runtime_devices:
            known_runtime_devices.add(device_id)
            devices_to_add.append(
                GHubRuntimeSensor(runtime_data, entry.entry_id, device_id, device_name, {})
            )
        elif sensor_type == "voltage" and device_id not in known_voltage_devices:
            known_voltage_devices.add(device_id)
            devices_to_add.append(
                GHubVoltageSensor(runtime_data, entry.entry_id, device_id, device_name, {})
            )

    if devices_to_add:
        async_add_entities(devices_to_add)

    @callback
    def async_add_sensors(payload: dict[str, Any]) -> None:
        entry_id = payload.get("entry_id", entry.entry_id)
        device_id = payload.get("deviceId")
        if not device_id:
            return
        device_name = payload.get("device_name", f"Logitech {device_id}")

        new_devices: list[GHubBaseSensor] = []
        if device_id not in known_battery_devices:
            known_battery_devices.add(device_id)
            new_devices.append(
                GHubBatterySensor(runtime_data, entry_id, device_id, device_name, payload)
            )

        if "mileage" in payload and device_id not in known_runtime_devices:
            known_runtime_devices.add(device_id)
            new_devices.append(
                GHubRuntimeSensor(runtime_data, entry_id, device_id, device_name, payload)
            )

        if "voltage" in payload and device_id not in known_voltage_devices:
            known_voltage_devices.add(device_id)
            new_devices.append(
                GHubVoltageSensor(runtime_data, entry_id, device_id, device_name, payload)
            )

        if new_devices:
            async_add_entities(new_devices)

    entry.async_on_unload(
        async_dispatcher_connect(
            hass,
            SIGNAL_NEW_DEVICE.format(entry_id=entry.entry_id),
            async_add_sensors,
        )
    )


class GHubBaseSensor(GHubBaseEntity, RestoreSensor):
    """Base class for G Hub sensors with state restoration."""

    def __init__(
        self,
        runtime_data: GHubRuntimeData,
        entry_id: str,
        device_id: str,
        device_name: str,
    ) -> None:
        """Initialize the base sensor."""
        super().__init__(runtime_data, entry_id, device_id, device_name)
        self._attr_native_value = None

    async def async_added_to_hass(self) -> None:
        """Restore last known sensor state only if no live value is set yet."""
        await super().async_added_to_hass()

        if self._attr_native_value is None:
            last_sensor_data = await self.async_get_last_sensor_data()
            if (
                self._attr_native_value is None
                and last_sensor_data is not None
                and last_sensor_data.native_value is not None
            ):
                self._attr_native_value = last_sensor_data.native_value


class GHubBatterySensor(GHubBaseSensor):
    """Representation of a Logitech G Hub battery percentage sensor."""

    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_translation_key = "battery"

    def __init__(
        self,
        runtime_data: GHubRuntimeData,
        entry_id: str,
        device_id: str,
        device_name: str,
        initial_payload: dict[str, Any],
    ) -> None:
        """Initialize the battery sensor."""
        super().__init__(runtime_data, entry_id, device_id, device_name)
        self._attr_unique_id = f"ghub_{entry_id}_{device_id}_battery"
        self._update_state(initial_payload)

    def _update_state(self, payload: dict[str, Any]) -> None:
        """Update battery percentage from payload, ignoring invalid readings."""
        percentage = payload.get("percentage")
        if percentage is not None:
            try:
                value = round(float(percentage))
            except (ValueError, TypeError):
                return
            if 0 <= value <= 100:
                self._attr_native_value = value


class GHubRuntimeSensor(GHubBaseSensor):
    """Representation of a Logitech G Hub estimated remaining runtime sensor."""

    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTime.HOURS
    _attr_suggested_display_precision = 1
    _attr_translation_key = "runtime"

    def __init__(
        self,
        runtime_data: GHubRuntimeData,
        entry_id: str,
        device_id: str,
        device_name: str,
        initial_payload: dict[str, Any],
    ) -> None:
        """Initialize the runtime sensor."""
        super().__init__(runtime_data, entry_id, device_id, device_name)
        self._attr_unique_id = f"ghub_{entry_id}_{device_id}_runtime"
        self._update_state(initial_payload)

    def _update_state(self, payload: dict[str, Any]) -> None:
        """Update estimated runtime in hours from payload."""
        if "mileage" in payload:
            mileage = payload.get("mileage")
            if mileage is None:
                return
            try:
                value = float(mileage)
            except (ValueError, TypeError):
                return
            if value >= 0.0:
                self._attr_native_value = value


class GHubVoltageSensor(GHubBaseSensor):
    """Diagnostic battery voltage sensor (populated by HID++ 0x1001 devices)."""

    _attr_device_class = SensorDeviceClass.VOLTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfElectricPotential.MILLIVOLT
    _attr_suggested_display_precision = 0
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_translation_key = "voltage"

    def __init__(
        self,
        runtime_data: GHubRuntimeData,
        entry_id: str,
        device_id: str,
        device_name: str,
        initial_payload: dict[str, Any],
    ) -> None:
        """Initialize the voltage sensor."""
        super().__init__(runtime_data, entry_id, device_id, device_name)
        self._attr_unique_id = f"ghub_{entry_id}_{device_id}_voltage"
        self._update_state(initial_payload)

    def _update_state(self, payload: dict[str, Any]) -> None:
        """Update battery voltage in mV from payload."""
        voltage = payload.get("voltage")
        if voltage is not None:
            try:
                value = float(voltage)
            except (ValueError, TypeError):
                return
            if value > 0.0:
                self._attr_native_value = value
