"""Client for Logitech G Hub WebSocket API with LGSTrayBattery HTTP fallback."""

from __future__ import annotations

import asyncio
import contextlib
import html
import json
import logging
import re
import xml.etree.ElementTree as StdET
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, unquote

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import (
    CONNECT_TIMEOUT_SECONDS,
    DEFAULT_ENABLE_HTTP_FALLBACK,
    DEFAULT_HTTP_PORT,
    DEFAULT_POLL_INTERVAL,
    DEFAULT_WS_PORT,
    DOMAIN,
    HTTP_TIMEOUT_SECONDS,
    INITIAL_BACKOFF_SECONDS,
    MAX_BACKOFF_SECONDS,
    SIGNAL_DEVICE_UPDATE,
    SIGNAL_NEW_DEVICE,
    WS_RECOVERY_INTERVAL,
)

try:
    from defusedxml import ElementTree as SafeET
except ImportError:  # pragma: no cover - Home Assistant ships defusedxml
    SafeET = StdET  # type: ignore[assignment]

_LOGGER = logging.getLogger(__name__)

_BATTERY_PATH_RE = re.compile(r"^/battery/(.+)/state$")
_DEV_ID_RE = re.compile(r"^dev[0-9a-zA-Z]+$")
# Matches LGSTrayBattery's "By Device ID" section:
#   {DeviceName} : <a href="/device/{DeviceId}">{DeviceId}</a>
_HTTP_BY_ID_RE = re.compile(
    r'([^<>]+?)\s*:\s*<a\s+href="/device/([^"/]+)">([^<]*)</a>',
    flags=re.IGNORECASE,
)
# Matches LGSTrayBattery's "By Device Name" section:
#   <a href="/device/{Uri.EscapeDataString(DeviceName)}">{DeviceName}</a>
_HTTP_LINK_RE = re.compile(
    r'<a\s+href="/device/([^"/]+)">([^<]*)</a>',
    flags=re.IGNORECASE,
)
_HTTP_PATH_RE = re.compile(r'/device/([^/"?#<\s]+)')

# Placeholder names emitted by LGSTrayBattery before a device initializes
_PLACEHOLDER_NAMES = frozenset({"not found", "not initialised", "not initialized"})


@dataclass
class GHubDeviceInfo:
    """Metadata for a discovered Logitech G Hub device."""

    device_id: str
    name: str
    device_type: str | None = None
    model: str | None = None
    sw_version: str | None = None
    serial_number: str | None = None


@dataclass
class GHubRuntimeData:
    """Runtime data stored on ConfigEntry.runtime_data."""

    client: GHubClient
    devices: dict[str, GHubDeviceInfo] = field(default_factory=dict)
    last_payloads: dict[str, dict[str, Any]] = field(default_factory=dict)
    connection_mode: str = "disconnected"
    connected: bool = False
    last_error: str | None = None
    last_update: str | None = None


def parse_locale_float(raw: str | None) -> float | None:
    """Parse floats formatted with either '.' or locale ',' decimal separators.

    LGSTrayBattery's LogiDevice.GetXmlData() formats numbers using C#'s
    current culture (e.g. '85,50' on German Windows).
    """
    if raw is None:
        return None
    cleaned = raw.strip().replace(",", ".")
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except (ValueError, TypeError):
        return None


def normalize_device_name(name: str) -> str:
    """Normalize a device name for stable matching between WS and HTTP."""
    return " ".join(html.unescape(unquote(name)).strip().lower().split())


def is_placeholder_device_name(name: str | None) -> bool:
    """Return True if the name is an uninitialized LGSTrayBattery placeholder."""
    if not name:
        return True
    return normalize_device_name(name) in _PLACEHOLDER_NAMES


def is_fallback_device_name(name: str, device_id: str) -> bool:
    """Return True if the name is a generated fallback or placeholder label."""
    return (
        is_placeholder_device_name(name)
        or name == f"Logitech {device_id}"
        or bool(_DEV_ID_RE.fullmatch(name))
    )


def parse_devices_list_payload(payload: Any) -> list[dict[str, Any]]:
    """Extract device info dictionaries from a G Hub /devices/list payload."""
    if isinstance(payload, dict):
        device_infos = payload.get("deviceInfos")
        if isinstance(device_infos, list):
            return [d for d in device_infos if isinstance(d, dict)]
    if isinstance(payload, list):
        return [d for d in payload if isinstance(d, dict)]
    return []


def parse_http_device_list(html_text: str) -> list[tuple[str, str]]:
    """Parse device IDs and names from LGSTrayBattery's '/' or '/devices' HTML page.

    LGSTrayBattery's HttpController lists every device twice:
      1. 'By Device ID':   {DeviceName} : <a href="/device/{DeviceId}">{DeviceId}</a>
      2. 'By Device Name': <a href="/device/{EscapedName}">{DeviceName}</a>

    We prefer the unambiguous 'By Device ID' entries (which preserve exact G Hub
    and HID++ IDs even when multiple identical models are connected) and fall
    back to generic links only if that section is absent.
    """
    out: list[tuple[str, str]] = []
    seen_ids: set[str] = set()

    for match in _HTTP_BY_ID_RE.finditer(html_text):
        raw_name = html.unescape(match.group(1).strip())
        dev_id = match.group(2).strip()
        if not dev_id or dev_id in seen_ids or is_placeholder_device_name(raw_name):
            continue
        seen_ids.add(dev_id)
        out.append((dev_id, raw_name))

    if out:
        return out

    # Fallback for older/custom HTTP servers without the 'By Device ID' format
    for match in _HTTP_LINK_RE.finditer(html_text):
        dev_id = match.group(1).strip()
        raw_name = html.unescape((match.group(2) or "").strip())
        if (
            not dev_id
            or dev_id in seen_ids
            or is_placeholder_device_name(raw_name)
            or _DEV_ID_RE.fullmatch(raw_name)
        ):
            continue
        seen_ids.add(dev_id)
        out.append((dev_id, raw_name))

    if not out:
        for match in _HTTP_PATH_RE.finditer(html_text):
            dev_id = match.group(1).strip()
            if not dev_id or dev_id in seen_ids or _DEV_ID_RE.fullmatch(dev_id):
                continue
            pretty = html.unescape(unquote(dev_id))
            if is_placeholder_device_name(pretty):
                continue
            seen_ids.add(dev_id)
            out.append((dev_id, pretty))

    return out


def parse_http_device_state(text: str, fallback_device_id: str) -> dict[str, Any] | None:
    """Parse XML payload returned by LGSTrayBattery's /device/{deviceIden} endpoint."""
    root: Any = None
    try:
        root = SafeET.fromstring(text)
    except (StdET.ParseError, ValueError, TypeError):
        # LGSTrayBattery interpolates DeviceName without XML-escaping ('&', etc.),
        # so keep the regex fallback below whenever XML parsing fails.
        root = None

    def read(*names: str) -> str | None:
        if root is not None:
            for name in names:
                value = root.findtext(f".//{name}")
                if value is not None:
                    return value
        for name in names:
            match = re.search(
                rf"<{name}>(.*?)</{name}>",
                text,
                flags=re.IGNORECASE | re.DOTALL,
            )
            if match:
                return match.group(1)
        return None

    xml_device_id = read("device_id")
    device_id = (
        xml_device_id.strip()
        if xml_device_id and not is_placeholder_device_name(xml_device_id)
        else fallback_device_id
    )

    xml_device_name = read("device_name")
    device_name = (
        html.unescape(xml_device_name.strip())
        if xml_device_name and not is_placeholder_device_name(xml_device_name)
        else None
    )

    xml_device_type = read("device_type")
    device_type = xml_device_type.strip() if xml_device_type and xml_device_type.strip() else None

    battery_val = parse_locale_float(read("battery_percent", "percentage"))
    voltage_val = parse_locale_float(read("battery_voltage"))
    mileage_val = parse_locale_float(read("mileage"))
    charging_raw = read("charging")

    payload: dict[str, Any] = {"deviceId": device_id}
    if device_name:
        payload["_http_device_name"] = device_name
    if device_type:
        payload["device_type"] = device_type

    has_metric = False

    # LGSTrayBattery initializes _batteryPercentage = -1 until the first real read.
    if battery_val is not None and 0.0 <= battery_val <= 100.0:
        payload["percentage"] = round(battery_val)
        has_metric = True

    # Only trust charging status if we have a valid battery reading (otherwise
    # uninitialized LogiDevice defaults PowerSupplyStatus=0 -> charging=False).
    if charging_raw is not None and has_metric:
        payload["charging"] = charging_raw.strip().lower() in ("1", "true", "yes", "on")

    # LGSTrayBattery emits 0.00 for HID++ devices that don't report mileage.
    if mileage_val is not None and mileage_val > 0.0:
        payload["mileage"] = mileage_val
        has_metric = True

    # HID++ 0x1001 devices report real battery voltage in mV (e.g. 3500..4200 mV);
    # G Hub and HID++ 0x1000/0x1004 report 0 or -1.
    if voltage_val is not None and voltage_val > 0.0:
        payload["voltage"] = voltage_val
        has_metric = True

    return payload if has_metric else None


async def async_validate_connection(
    hass: HomeAssistant,
    host: str,
    ws_port: int = DEFAULT_WS_PORT,
    http_port: int = DEFAULT_HTTP_PORT,
    enable_http_fallback: bool = DEFAULT_ENABLE_HTTP_FALLBACK,
) -> bool:
    """Test whether G Hub WebSocket or LGSTrayBattery HTTP is reachable."""
    session = async_get_clientsession(hass)

    ws_uri = f"ws://{host}:{ws_port}"
    ws_headers = {
        "Host": f"localhost:{ws_port}",
        "Origin": "file://",
        "Pragma": "no-cache",
        "Cache-Control": "no-cache",
    }
    try:
        async with session.ws_connect(
            ws_uri,
            headers=ws_headers,
            protocols=("json",),
            heartbeat=None,
            timeout=CONNECT_TIMEOUT_SECONDS,
        ) as ws:
            await ws.close()
            return True
    except (aiohttp.ClientError, TimeoutError, OSError) as err:
        _LOGGER.debug("WebSocket validation failed for %s: %s", ws_uri, err)

    if enable_http_fallback:
        http_url = f"http://{host}:{http_port}/"
        timeout = aiohttp.ClientTimeout(total=CONNECT_TIMEOUT_SECONDS)
        try:
            async with session.get(http_url, timeout=timeout) as resp:
                if resp.status < 500:
                    return True
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            _LOGGER.debug("HTTP fallback validation failed for %s: %s", http_url, err)

    return False


class GHubClient:
    """Manages G Hub WebSocket connection and LGSTrayBattery HTTP fallback."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry_id: str,
        host: str,
        ws_port: int = DEFAULT_WS_PORT,
        http_port: int = DEFAULT_HTTP_PORT,
        poll_interval: int = DEFAULT_POLL_INTERVAL,
        enable_http_fallback: bool = DEFAULT_ENABLE_HTTP_FALLBACK,
    ) -> None:
        """Initialize the G Hub client."""
        self.hass = hass
        self.entry_id = entry_id
        self.host = host
        self.ws_port = ws_port
        self.http_port = http_port
        self.poll_interval = poll_interval
        self.enable_http_fallback = enable_http_fallback

        self.runtime_data: GHubRuntimeData | None = None
        self._session = async_get_clientsession(hass)
        self._active_ws: aiohttp.ClientWebSocketResponse | None = None
        self._stop_event = asyncio.Event()
        self._name_to_device_id: dict[str, str] = {}
        self._raw_to_canonical_id: dict[str, str] = {}
        self._logged_offline = False

    def seed_known_devices_from_registries(self) -> None:
        """Seed known device IDs and names from registries for seamless upgrades."""
        if self.runtime_data is None:
            return

        entity_reg = er.async_get(self.hass)
        device_reg = dr.async_get(self.hass)
        prefix = f"ghub_{self.entry_id}_"

        for entity_entry in er.async_entries_for_config_entry(entity_reg, self.entry_id):
            if not entity_entry.unique_id.startswith(prefix):
                continue
            remainder = entity_entry.unique_id.removeprefix(prefix)
            if "_" not in remainder:
                continue
            device_id, _ = remainder.rsplit("_", 1)
            if not device_id or device_id in self.runtime_data.devices:
                continue

            device_name = f"Logitech {device_id}"
            model: str | None = None
            sw_version: str | None = None
            serial_number: str | None = None

            if entity_entry.device_id:
                device = device_reg.async_get(entity_entry.device_id)
                if device:
                    if device.name:
                        device_name = device.name
                    model = device.model
                    sw_version = device.sw_version
                    serial_number = device.serial_number

            self.runtime_data.devices[device_id] = GHubDeviceInfo(
                device_id=device_id,
                name=device_name,
                model=model,
                sw_version=sw_version,
                serial_number=serial_number,
            )
            if not is_fallback_device_name(device_name, device_id):
                norm = normalize_device_name(device_name)
                if norm and norm not in self._name_to_device_id:
                    self._name_to_device_id[norm] = device_id

    async def async_stop(self) -> None:
        """Signal the listener loop to stop and close any active WebSocket."""
        self._stop_event.set()
        if self._active_ws is not None and not self._active_ws.closed:
            await self._active_ws.close()

    def _resolve_device_id(self, raw_device_id: str, device_name: str | None = None) -> str:
        """Map WS and HTTP IDs to a single canonical ID without breaking existing devices."""
        if raw_device_id in self._raw_to_canonical_id:
            return self._raw_to_canonical_id[raw_device_id]

        if self.runtime_data and raw_device_id in self.runtime_data.devices:
            self._raw_to_canonical_id[raw_device_id] = raw_device_id
            return raw_device_id

        if device_name and not is_fallback_device_name(device_name, raw_device_id):
            norm = normalize_device_name(device_name)
            existing_id = self._name_to_device_id.get(norm)
            if existing_id:
                self._raw_to_canonical_id[raw_device_id] = existing_id
                return existing_id

        self._raw_to_canonical_id[raw_device_id] = raw_device_id
        return raw_device_id

    def _register_or_update_device(
        self,
        raw_device_id: str,
        name: str | None = None,
        *,
        device_type: str | None = None,
        model: str | None = None,
        sw_version: str | None = None,
        serial_number: str | None = None,
    ) -> str:
        """Store or update device metadata and synchronize name with the Device Registry."""
        clean_name = None if is_placeholder_device_name(name) else name
        canonical_id = self._resolve_device_id(raw_device_id, clean_name)
        if self.runtime_data is None:
            return canonical_id

        existing = self.runtime_data.devices.get(canonical_id)
        resolved_name = clean_name or (existing.name if existing else f"Logitech {canonical_id}")

        if existing is None:
            info = GHubDeviceInfo(
                device_id=canonical_id,
                name=resolved_name,
                device_type=device_type,
                model=model,
                sw_version=sw_version,
                serial_number=serial_number,
            )
            self.runtime_data.devices[canonical_id] = info
        else:
            info = existing
            name_improved = (
                clean_name is not None
                and not is_fallback_device_name(clean_name, canonical_id)
                and (is_fallback_device_name(existing.name, canonical_id) or existing.name != clean_name)
            )
            if name_improved:
                info.name = clean_name
            if device_type and info.device_type != device_type:
                info.device_type = device_type
            if model and info.model != model:
                info.model = model
            if sw_version and info.sw_version != sw_version:
                info.sw_version = sw_version
            if serial_number and info.serial_number != serial_number:
                info.serial_number = serial_number

            if name_improved or model or sw_version or serial_number:
                self._sync_device_registry(info)

        if not is_fallback_device_name(info.name, canonical_id):
            norm = normalize_device_name(info.name)
            if norm and norm not in self._name_to_device_id:
                self._name_to_device_id[norm] = canonical_id

        return canonical_id

    def _sync_device_registry(self, info: GHubDeviceInfo) -> None:
        """Update Device Registry metadata when better info arrives from G Hub."""
        device_reg = dr.async_get(self.hass)
        device = device_reg.async_get_device(identifiers={(DOMAIN, info.device_id)})
        if device is None:
            return

        updates: dict[str, Any] = {}
        if not device.name_by_user and device.name != info.name:
            updates["name"] = info.name
        if info.model and device.model != info.model:
            updates["model"] = info.model
        if info.sw_version and device.sw_version != info.sw_version:
            updates["sw_version"] = info.sw_version
        if info.serial_number and device.serial_number != info.serial_number:
            updates["serial_number"] = info.serial_number

        if updates:
            device_reg.async_update_device(device.id, **updates)

    def _emit_payload(
        self,
        raw_payload: dict[str, Any],
        device_id_from_path: str | None = None,
        device_name: str | None = None,
    ) -> None:
        """Normalize and dispatch a battery payload to HA entities."""
        path = str(raw_payload.get("_path", ""))
        raw_device_id = raw_payload.get("deviceId") or device_id_from_path
        if not raw_device_id:
            match = _BATTERY_PATH_RE.match(path)
            if match:
                raw_device_id = match.group(1)
        if not raw_device_id:
            return

        effective_name = raw_payload.get("_http_device_name") or device_name
        device_type = raw_payload.get("device_type")
        canonical_id = self._register_or_update_device(
            str(raw_device_id),
            str(effective_name) if effective_name else None,
            device_type=str(device_type) if device_type else None,
        )
        resolved_name = (
            self.runtime_data.devices[canonical_id].name
            if self.runtime_data and canonical_id in self.runtime_data.devices
            else f"Logitech {canonical_id}"
        )

        # Copy payload without internal helper keys instead of mutating caller's dict
        payload = {k: v for k, v in raw_payload.items() if k != "_http_device_name"}
        payload["deviceId"] = canonical_id
        payload["entry_id"] = self.entry_id
        payload["device_name"] = resolved_name

        if self.runtime_data is not None:
            self.runtime_data.last_payloads[canonical_id] = payload
            self.runtime_data.last_update = datetime.now(UTC).isoformat()

        async_dispatcher_send(
            self.hass,
            SIGNAL_NEW_DEVICE.format(entry_id=self.entry_id),
            payload,
        )
        async_dispatcher_send(
            self.hass,
            SIGNAL_DEVICE_UPDATE.format(entry_id=self.entry_id, device_id=canonical_id),
            payload,
        )

    def _set_connection_state(
        self,
        mode: str,
        connected: bool,
        error: str | None = None,
    ) -> None:
        """Update connection diagnostics on runtime_data."""
        if self.runtime_data is None:
            return
        self.runtime_data.connection_mode = mode
        self.runtime_data.connected = connected
        self.runtime_data.last_error = error

    async def async_run(self) -> None:
        """Main background loop: WebSocket primary with automatic HTTP fallback and recovery."""
        backoff = INITIAL_BACKOFF_SECONDS

        while not self._stop_event.is_set():
            try:
                await self._run_ws()
                backoff = INITIAL_BACKOFF_SECONDS
            except asyncio.CancelledError:
                self._set_connection_state("disconnected", False)
                raise
            except (aiohttp.ClientError, TimeoutError, OSError) as ws_exc:
                _LOGGER.debug("G Hub WebSocket unavailable (%s)", ws_exc)
                self._set_connection_state("disconnected", False, str(ws_exc))

                if self.enable_http_fallback and not self._stop_event.is_set():
                    try:
                        recovered_ws = await self._run_http_poll()
                        backoff = INITIAL_BACKOFF_SECONDS
                        if recovered_ws:
                            _LOGGER.info(
                                "G Hub WebSocket on %s:%s is reachable again; switching back from HTTP fallback",
                                self.host,
                                self.ws_port,
                            )
                            continue
                    except asyncio.CancelledError:
                        self._set_connection_state("disconnected", False)
                        raise
                    except (aiohttp.ClientError, TimeoutError, OSError) as http_exc:
                        self._set_connection_state("disconnected", False, str(http_exc))
                        if not self._logged_offline:
                            _LOGGER.debug(
                                "PC %s appears offline (WS and HTTP fallback unreachable). Backing off.",
                                self.host,
                            )
                            self._logged_offline = True
                    except Exception as http_exc:  # noqa: BLE001
                        self._set_connection_state("disconnected", False, str(http_exc))
                        _LOGGER.warning(
                            "Unexpected error in HTTP fallback for %s: %s",
                            self.host,
                            http_exc,
                        )
            except Exception as exc:  # noqa: BLE001
                self._set_connection_state("disconnected", False, str(exc))
                _LOGGER.warning("Unexpected error in G Hub WebSocket listener for %s: %s", self.host, exc)

            if self._stop_event.is_set():
                break

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                break
            except TimeoutError:
                backoff = min(backoff * 2, MAX_BACKOFF_SECONDS)

    async def _run_ws(self) -> None:
        """Connect to G Hub's native WebSocket API and stream battery events."""
        uri = f"ws://{self.host}:{self.ws_port}"
        headers = {
            "Host": f"localhost:{self.ws_port}",
            "Origin": "file://",
            "Pragma": "no-cache",
            "Cache-Control": "no-cache",
        }

        # Explicitly disable WebSocket-level ping/pong (heartbeat=None) because
        # Logitech G Hub does not answer standard WS ping frames.
        async with self._session.ws_connect(
            uri,
            headers=headers,
            protocols=("json",),
            heartbeat=None,
            timeout=CONNECT_TIMEOUT_SECONDS,
        ) as ws:
            self._active_ws = ws
            self._logged_offline = False
            self._set_connection_state("websocket", True, None)
            _LOGGER.info("Connected to G Hub WebSocket at %s", uri)

            try:
                for msg in (
                    {"msgId": "1", "verb": "SUBSCRIBE", "path": "/battery/state/changed"},
                    {"msgId": "2", "verb": "SUBSCRIBE", "path": "/devices/state/changed"},
                    {"msgId": "3", "verb": "GET", "path": "/devices/list"},
                ):
                    await ws.send_json(msg)

                async for ws_msg in ws:
                    if self._stop_event.is_set():
                        break

                    if ws_msg.type == aiohttp.WSMsgType.TEXT:
                        await self._handle_ws_text(ws, ws_msg.data)
                    elif ws_msg.type == aiohttp.WSMsgType.ERROR:
                        raise ws.exception() or aiohttp.ClientError("WebSocket error")
                    elif ws_msg.type in (
                        aiohttp.WSMsgType.CLOSE,
                        aiohttp.WSMsgType.CLOSED,
                        aiohttp.WSMsgType.CLOSING,
                    ):
                        break
            finally:
                self._active_ws = None

        if not self._stop_event.is_set():
            raise aiohttp.ClientError("G Hub WebSocket connection closed")

    async def _handle_ws_text(
        self,
        ws: aiohttp.ClientWebSocketResponse,
        raw: str,
    ) -> None:
        """Process a single JSON message from the G Hub WebSocket."""
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            _LOGGER.debug("Non-JSON message from G Hub: %r", raw)
            return

        if not isinstance(data, dict):
            return

        path = str(data.get("path", ""))
        payload = data.get("payload")

        if isinstance(payload, str):
            with contextlib.suppress(json.JSONDecodeError):
                payload = json.loads(payload)

        if path == "/devices/state/changed":
            state = payload.get("state") if isinstance(payload, dict) else None
            if state == "active":
                await ws.send_json(
                    {"msgId": "refresh_list", "verb": "GET", "path": "/devices/list"}
                )
            return

        if path == "/devices/list":
            for device in parse_devices_list_payload(payload):
                dev_id = device.get("id") or device.get("deviceId")
                if not dev_id:
                    continue

                # Skip wired/non-battery devices when G Hub explicitly reports
                # capabilities.hasBatteryStatus == False.
                capabilities = device.get("capabilities")
                if isinstance(capabilities, dict) and capabilities.get("hasBatteryStatus") is False:
                    _LOGGER.debug("Skipping non-battery G Hub device %s", dev_id)
                    continue

                name = (
                    device.get("extendedDisplayName")
                    or device.get("deviceModel")
                    or f"Logitech {dev_id}"
                )
                self._register_or_update_device(
                    str(dev_id),
                    str(name),
                    device_type=device.get("deviceType"),
                    model=device.get("deviceModel"),
                    sw_version=device.get("firmwareVersion"),
                    serial_number=device.get("serialNumber"),
                )
                await ws.send_json(
                    {
                        "msgId": f"get_{dev_id}",
                        "verb": "GET",
                        "path": f"/battery/{dev_id}/state",
                    }
                )
            return

        if (
            path == "/battery/state/changed" or _BATTERY_PATH_RE.match(path)
        ) and isinstance(payload, dict):
            payload_with_path = dict(payload)
            payload_with_path["_path"] = path
            self._emit_payload(payload_with_path)

    async def _is_ws_port_open(self) -> bool:
        """Lightweight TCP probe to check if G Hub WebSocket port is back online."""
        try:
            _, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.ws_port),
                timeout=2.0,
            )
            writer.close()
            await writer.wait_closed()
            return True
        except (OSError, TimeoutError):
            return False

    async def _run_http_poll(self) -> bool:
        """Poll LGSTrayBattery HTTP server; returns True when WS becomes reachable again."""
        base = f"http://{self.host}:{self.http_port}"
        timeout = aiohttp.ClientTimeout(total=HTTP_TIMEOUT_SECONDS)
        last_ws_probe = asyncio.get_running_loop().time()
        announced = False

        while not self._stop_event.is_set():
            device_list = await self._http_list_devices(base, timeout)
            if not announced:
                _LOGGER.info("Connected to LGSTrayBattery HTTP fallback at %s", base)
                self._logged_offline = False
                announced = True
            self._set_connection_state("http_fallback", True, None)

            if not device_list:
                _LOGGER.debug("HTTP fallback: no devices found at %s/", base)

            for raw_device_id, device_name in device_list:
                pretty_name = device_name or html.unescape(unquote(raw_device_id))
                payload = await self._http_get_device_state(base, raw_device_id, timeout)
                if payload:
                    self._emit_payload(
                        payload,
                        device_id_from_path=raw_device_id,
                        device_name=pretty_name,
                    )

            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stop_event.wait(), timeout=self.poll_interval)
                return False

            # Periodically probe whether the native G Hub WebSocket is available again
            now = asyncio.get_running_loop().time()
            if now - last_ws_probe >= WS_RECOVERY_INTERVAL:
                last_ws_probe = now
                if await self._is_ws_port_open():
                    return True

        return False

    async def _http_list_devices(
        self,
        base: str,
        timeout: aiohttp.ClientTimeout,
    ) -> list[tuple[str, str]]:
        """Fetch and parse available devices from LGSTrayBattery."""
        async with self._session.get(f"{base}/", timeout=timeout) as resp:
            resp.raise_for_status()
            text = await resp.text()
        return parse_http_device_list(text)

    async def _http_get_device_state(
        self,
        base: str,
        device_id: str,
        timeout: aiohttp.ClientTimeout,
    ) -> dict[str, Any] | None:
        """Fetch and parse battery metrics for a single device via HTTP."""
        encoded_id = quote(device_id, safe="%")
        async with self._session.get(f"{base}/device/{encoded_id}", timeout=timeout) as resp:
            resp.raise_for_status()
            text = await resp.text()
        return parse_http_device_state(text, device_id)
