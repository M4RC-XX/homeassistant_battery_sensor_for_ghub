import asyncio
import json
import logging
import re
import html
import xml.etree.ElementTree as ET

import aiohttp
import websockets
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import CONF_HOST, DOMAIN

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.BINARY_SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {"device_names": {}, "ws_task": None}
    host = entry.data[CONF_HOST]

    task = hass.loop.create_task(ghub_listener_with_http_fallback(hass, entry.entry_id, host))
    hass.data[DOMAIN][entry.entry_id]["ws_task"] = task

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        task = hass.data[DOMAIN][entry.entry_id]["ws_task"]
        if task:
            task.cancel()
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok


def _emit_payload(hass: HomeAssistant, entry_id: str, payload: dict, device_id_from_path: str | None = None):
    path = payload.get("_path", "")
    device_id = payload.get("deviceId") or device_id_from_path
    if not device_id:
        m = re.match(r"^/battery/(.+)/state$", path)
        if m:
            device_id = m.group(1)
    if not device_id:
        return

    device_name = hass.data[DOMAIN][entry_id]["device_names"].get(device_id, f"Logitech {device_id}")
    payload["deviceId"] = device_id
    payload["entry_id"] = entry_id
    payload["device_name"] = device_name

    async_dispatcher_send(hass, f"{entry_id}_ghub_battery_update", payload)
    async_dispatcher_send(hass, f"{entry_id}_ghub_battery_{device_id}", payload)


def _parse_devices_list_payload(payload: dict) -> list[dict]:
    if isinstance(payload, dict):
        if isinstance(payload.get("deviceInfos"), list):
            return payload.get("deviceInfos", [])
    if isinstance(payload, list):
        return payload
    return []


async def ghub_listener_with_http_fallback(hass: HomeAssistant, entry_id: str, host: str):
    while True:
        try:
            await _run_ws(hass, entry_id, host)
        except asyncio.CancelledError:
            break
        except Exception as exc:
            _LOGGER.debug("G Hub WebSocket disconnected (%s). Trying HTTP fallback.", exc)
            try:
                await _run_http_poll(hass, entry_id, host)
            except asyncio.CancelledError:
                break
            except Exception as http_exc:
                error_str = str(http_exc).lower()
                # Log-Spam verhindern, wenn PC offline ist
                if "connect call failed" in error_str or "clientconnectorerror" in error_str or "timeout" in error_str or "host is unreachable" in error_str:
                    _LOGGER.debug("PC seems offline (HTTP fallback failed). Retry in 10s")
                else:
                    _LOGGER.warning("HTTP fallback failed (%s). Retry in 10s", http_exc)
                await asyncio.sleep(10)


async def _run_ws(hass: HomeAssistant, entry_id: str, host: str):
    uri = f"ws://{host}:9010"
    headers = {
        "Host": "localhost:9010",
        "Origin": "file://",
        "Pragma": "no-cache",
        "Cache-Control": "no-cache",
    }

    # Ping Interval und Timeout entfernt, um Abbrüche durch fehlendes G Hub Ping-Pong zu vermeiden
    async with websockets.connect(
        uri,
        additional_headers=headers,
        subprotocols=["json"],
    ) as ws:
        _LOGGER.info("Connected to G Hub WebSocket at %s", uri)

        for msg in (
            {"msgId": "1", "verb": "SUBSCRIBE", "path": "/battery/state/changed"},
            {"msgId": "2", "verb": "SUBSCRIBE", "path": "/devices/state/changed"},
            {"msgId": "3", "verb": "GET", "path": "/devices/list"},
        ):
            await ws.send(json.dumps(msg))

        while True:
            raw = await ws.recv()
            try:
                data = json.loads(raw)
            except Exception:
                _LOGGER.debug("Non-JSON message from G Hub: %r", raw)
                continue

            path = data.get("path", "")
            payload = data.get("payload")

            if isinstance(payload, str):
                try:
                    payload = json.loads(payload)
                except Exception:
                    pass

            if path == "/devices/state/changed":
                state = payload.get("state") if isinstance(payload, dict) else None
                if state == "active":
                    await ws.send(json.dumps({"msgId": "refresh_list", "verb": "GET", "path": "/devices/list"}))
                continue

            if path == "/devices/list":
                for device in _parse_devices_list_payload(payload):
                    if not isinstance(device, dict):
                        continue
                    dev_id = device.get("id") or device.get("deviceId")
                    name = device.get("extendedDisplayName") or device.get("deviceModel") or f"Logitech {dev_id}"
                    if dev_id:
                        hass.data[DOMAIN][entry_id]["device_names"][dev_id] = name
                        await ws.send(json.dumps({"msgId": f"get_{dev_id}", "verb": "GET", "path": f"/battery/{dev_id}/state"}))
                continue

            if path == "/battery/state/changed" or re.match(r"^/battery/.+/state$", path):
                if isinstance(payload, dict):
                    payload["_path"] = path
                    _emit_payload(hass, entry_id, payload)


async def _run_http_poll(hass: HomeAssistant, entry_id: str, host: str):
    base = f"http://{host}:12321"
    timeout = aiohttp.ClientTimeout(total=10)
    _LOGGER.info("Starting HTTP fallback polling at %s", base)

    async with aiohttp.ClientSession(timeout=timeout) as session:
        while True:
            device_ids = await _http_list_devices(session, base)
            if not device_ids:
                _LOGGER.debug("HTTP fallback: no devices found at %s/", base)

            _cleanup_stale_dev_mappings(hass, entry_id)

            for device_id, device_name in device_ids:
                pretty_name = device_name or _pretty_name_from_device_id(device_id)
                hass.data[DOMAIN][entry_id]["device_names"][device_id] = pretty_name

                payload = await _http_get_device_state(session, base, device_id)
                if payload:
                    payload = _normalize_http_payload(device_id, payload)
                    _emit_payload(hass, entry_id, payload, device_id_from_path=device_id)

            await asyncio.sleep(30)


async def _http_list_devices(session: aiohttp.ClientSession, base: str) -> list[tuple[str, str]]:
    async with session.get(f"{base}/") as resp:
        resp.raise_for_status()
        text = await resp.text()

    out: list[tuple[str, str]] = []
    for m in re.finditer(r'<a\s+href="/device/([^"/]+)">([^<]*)</a>', text, flags=re.IGNORECASE):
        dev_id = m.group(1)
        name = html.unescape((m.group(2) or "").strip()) or f"Logitech {dev_id}"

        if re.fullmatch(r"dev[0-9a-zA-Z]+", name):
            continue

        out.append((dev_id, name))

    if not out:
        for m in re.finditer(r"/device/([^/\"?#<\s]+)", text):
            dev_id = m.group(1)
            if re.fullmatch(r"dev[0-9a-zA-Z]+", dev_id):
                continue
            pretty = html.unescape(dev_id).replace("%20", " ")
            out.append((dev_id, pretty))

    seen = set()
    deduped = []
    for d in out:
        if d[0] in seen:
            continue
        seen.add(d[0])
        deduped.append(d)
    return deduped


def _is_pretty_device_id(device_id: str) -> bool:
    return not bool(re.fullmatch(r"dev[0-9a-zA-Z]+", device_id))


def _pretty_name_from_device_id(device_id: str) -> str:
    return html.unescape(device_id).replace("%20", " ")


def _normalize_http_payload(device_id: str, payload: dict) -> dict:
    payload["deviceId"] = device_id
    return payload


def _cleanup_stale_dev_mappings(hass: HomeAssistant, entry_id: str):
    stale = [k for k in hass.data[DOMAIN][entry_id]["device_names"].keys() if re.fullmatch(r"dev[0-9a-zA-Z]+", k)]
    for k in stale:
        hass.data[DOMAIN][entry_id]["device_names"].pop(k, None)


async def _http_get_device_state(session: aiohttp.ClientSession, base: str, device_id: str) -> dict | None:
    async with session.get(f"{base}/device/{device_id}") as resp:
        resp.raise_for_status()
        text = await resp.text()

    def read(*names):
        try:
            root = ET.fromstring(text)
            for n in names:
                v = root.findtext(f".//{n}")
                if v is not None:
                    return v
        except Exception:
            pass

        for n in names:
            m = re.search(rf"<{n}>(.*?)</{n}>", text, flags=re.IGNORECASE | re.DOTALL)
            if m:
                return m.group(1)
        return None

    battery = read("battery_percent", "percentage")
    charging = read("charging")
    mileage = read("mileage")

    payload: dict = {"deviceId": device_id}
    if battery is not None:
        try:
            payload["percentage"] = int(float(battery))
        except Exception:
            pass
    if charging is not None:
        payload["charging"] = str(charging).strip().lower() in ("1", "true", "yes", "on")
    if mileage is not None:
        try:
            payload["mileage"] = float(mileage)
        except Exception:
            pass

    return payload if len(payload) > 1 else None