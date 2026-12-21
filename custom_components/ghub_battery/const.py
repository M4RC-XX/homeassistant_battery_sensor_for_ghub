"""Constants for the Battery Sensor for G Hub integration."""

from __future__ import annotations

DOMAIN = "ghub_battery"

CONF_HOST = "host"
CONF_WS_PORT = "ws_port"
CONF_HTTP_PORT = "http_port"
CONF_POLL_INTERVAL = "poll_interval"
CONF_ENABLE_HTTP_FALLBACK = "enable_http_fallback"

DEFAULT_WS_PORT = 9010
DEFAULT_HTTP_PORT = 12321
DEFAULT_POLL_INTERVAL = 30
DEFAULT_ENABLE_HTTP_FALLBACK = True

MIN_POLL_INTERVAL = 10
MAX_POLL_INTERVAL = 300

WS_RECOVERY_INTERVAL = 120
INITIAL_BACKOFF_SECONDS = 10
MAX_BACKOFF_SECONDS = 60
CONNECT_TIMEOUT_SECONDS = 5
HTTP_TIMEOUT_SECONDS = 10

SIGNAL_NEW_DEVICE = f"{DOMAIN}_update_{{entry_id}}"
SIGNAL_DEVICE_UPDATE = f"{DOMAIN}_device_{{entry_id}}_{{device_id}}"
