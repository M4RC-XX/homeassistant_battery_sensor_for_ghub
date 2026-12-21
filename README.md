[![Version](https://img.shields.io/github/v/release/M4RC-XX/homeassistant_battery_sensor_for_ghub?style=for-the-badge)](https://github.com/M4RC-XX/homeassistant_battery_sensor_for_ghub/releases)
[![Downloads](https://img.shields.io/github/downloads/M4RC-XX/homeassistant_battery_sensor_for_ghub/total?style=for-the-badge)](https://github.com/M4RC-XX/homeassistant_battery_sensor_for_ghub/releases)
[![Contributors](https://img.shields.io/github/contributors/M4RC-XX/homeassistant_battery_sensor_for_ghub?style=for-the-badge)](https://github.com/M4RC-XX/homeassistant_battery_sensor_for_ghub/graphs/contributors)
[![Validate](https://img.shields.io/github/actions/workflow/status/M4RC-XX/homeassistant_battery_sensor_for_ghub/validate.yml?style=for-the-badge&label=Validate)](https://github.com/M4RC-XX/homeassistant_battery_sensor_for_ghub/actions/workflows/validate.yml)
<br>
<p align="center">
  <img src="https://raw.githubusercontent.com/M4RC-XX/homeassistant_battery_sensor_for_ghub/main/images/logo.png" width="100" height="100" alt="G Hub Battery Sensor Logo">
</p>

# Battery Sensor for G Hub (Unofficial)

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> [!TIP]
> **Deutschsprachige Anleitung:** Eine deutsche Version dieser Dokumentation findest du [weiter unten](#-deutsche-anleitung).

An unofficial but powerful Home Assistant integration for Logitech devices managed by G Hub. Monitor your peripherals' battery levels, estimated remaining runtimes, and charging states directly from your smart home dashboard.

## ✨ Features

* **Auto-Discovery:** Automatically finds, names, and registers all connected wireless peripherals (Mice, Keyboards, and Headsets).
* **Precise Battery Metrics:** Live updates for battery percentages (`%`) pulled directly from the device firmware.
* **Estimated Runtime Tracking:** Native `duration` sensors displaying estimated remaining hours with automatic Home Assistant formatting.
* **Charging Status:** Native binary entity mapping (`battery_charging`) to show instantly when a charging cable is attached.
* **Hybrid Architecture (Push & Fallback with Auto-Recovery):** Uses Home Assistant's built-in `aiohttp` session for persistent WebSocket push updates. If the WebSocket drops, it seamlessly falls back to HTTP polling via LGSTrayBattery and automatically switches back to WebSockets once G Hub is reachable again.
* **State Restoration:** Elegantly remembers and freezes the last known battery states when your PC goes to sleep or is turned off.
* **Reconfigure & Options:** Change your PC's IP address via **Reconfigure** without losing entities or history, and customize ports, polling intervals, or HTTP fallback via **Configure**.
* **Diagnostics & Local Brand Icons:** Includes Home Assistant diagnostics download (with IP/serial redaction) and bundled local brand icons (HA 2026.3+).
* **Seamless Upgrades:** Updating from v2.0.0 preserves all existing devices, entity IDs, and long-term statistics without data loss.

---

## 🛠️ Prerequisites

* **Home Assistant:** `2025.9.0` or newer.
* To achieve a bulletproof connection, this integration uses a hybrid approach: It talks to the native G Hub API via WebSockets (Port 9010) and optionally uses **LGSTrayBattery** (Port 12321) as an HTTP fallback.

1. Ensure <a href="https://github.com/gratis-katze/LGSTrayBattery">**LGSTrayBattery**</a> is running on your PC (optional, recommended for fallback).
2. Check your LGSTrayBattery `appsettings.toml` and ensure the `[HTTPServer]` block is configured:
   ```toml
   [HTTPServer]
   enabled = true
   addr = "0.0.0.0"
   port = 12321
   useIpv6 = false
   ```
3. Open your Windows Terminal (PowerShell or Command Prompt) **as Administrator** and execute the following commands to configure port proxying and your local firewall:

```powershell
# Redirect incoming network requests on Port 9010 to G Hub's local interface
netsh interface portproxy add v4tov4 listenport=9010 listenaddress=0.0.0.0 connectport=9010 connectaddress=127.0.0.1

# Allow incoming TCP traffic on Port 9010 (G Hub) through the Windows Defender Firewall
netsh advfirewall firewall add rule name="Logitech G Hub WebSocket Proxy" dir=in action=allow protocol=TCP localport=9010

# Allow incoming TCP traffic on Port 12321 (LGSTrayBattery Fallback) through the Windows Defender Firewall
netsh advfirewall firewall add rule name="LGSTrayBattery HTTP" dir=in action=allow protocol=TCP localport=12321
```

## 📦 Installation

### Option 1: HACS (Recommended)

<a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=M4RC-XX&repository=homeassistant_battery_sensor_for_ghub&category=integration" target="_blank"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open your Home Assistant instance and open a repository inside the Home Assistant Community Store." /></a>

1. Open **HACS** in your Home Assistant dashboard.
2. Click the three dots in the top-right corner and select **Custom repositories**.
3. Paste the repository URL: `https://github.com/M4RC-XX/homeassistant_battery_sensor_for_ghub`
4. Choose **Integration** as the category and click **Add**.
5. Find **Battery Sensor for G Hub** in HACS, click **Download**, and **Restart** Home Assistant.

### Option 2: Manual Installation
1. Download `ghub_battery.zip` from the latest GitHub release.
2. Extract its contents into `<config_dir>/custom_components/ghub_battery/`.
3. **Restart** Home Assistant.

---

## ⚙️ Configuration

1. Go to **Settings -> Devices & Services**.
2. Click **Add Integration** in the bottom-right corner.
3. Search for **Battery Sensor for G Hub**.
4. Enter the static IPv4 address or hostname of your Windows PC when prompted.
5. Click **Submit** — the connection is verified automatically and your connected devices appear right away.
6. To change the IP address later without losing history, open the integration menu (`⋮`) and select **Reconfigure**. To customize ports or HTTP fallback settings, click **Configure**.

---

## 🇩🇪 Deutsche Anleitung

### Voraussetzungen
* **Home Assistant:** Version `2025.9.0` oder neuer.
* Um eine ausfallsichere Verbindung zu gewährleisten, nutzt diese Integration einen Hybrid-Ansatz: Native G Hub WebSockets (Port 9010) für sofortige Push-Updates und optional **LGSTrayBattery** (Port 12321) als HTTP-Fallback mit automatischer Rückkehr zum WebSocket.

1. Stelle sicher, dass <a href="https://github.com/gratis-katze/LGSTrayBattery">**LGSTrayBattery**</a> auf deinem PC läuft (optional, für den HTTP-Fallback empfohlen).
2. Prüfe in der `appsettings.toml` von LGSTrayBattery, ob der `[HTTPServer]`-Block korrekt ist:
   ```toml
   [HTTPServer]
   enabled = true
   addr = "0.0.0.0"
   port = 12321
   useIpv6 = false
   ```
3. Öffne die PowerShell oder Eingabeaufforderung unter Windows **als Administrator** und führe folgende Befehle aus, um den Datenverkehr zu erlauben:

```powershell
# Leitet externe Netzwerkanfragen auf Port 9010 an das interne G Hub Interface weiter
netsh interface portproxy add v4tov4 listenport=9010 listenaddress=0.0.0.0 connectport=9010 connectaddress=127.0.0.1

# Erstellt eine Firewall-Regel für die G Hub WebSockets (Port 9010)
netsh advfirewall firewall add rule name="Logitech G Hub WebSocket Proxy" dir=in action=allow protocol=TCP localport=9010

# Erstellt eine Firewall-Regel für den LGSTrayBattery HTTP-Fallback (Port 12321)
netsh advfirewall firewall add rule name="LGSTrayBattery HTTP" dir=in action=allow protocol=TCP localport=12321
```

### Installation & Update
Füge dieses Repository als „Benutzerdefiniertes Repository“ in HACS (Kategorie: Integration) mit der URL `https://github.com/M4RC-XX/homeassistant_battery_sensor_for_ghub` hinzu, lade es herunter und starte Home Assistant neu. Ein Update von älteren Versionen (z. B. v2.0.0) übernimmt alle bestehenden Geräte, Entitäten und Verlaufsdaten nahtlos.

### Einrichtung & Anpassung
1. Gehe auf **Einstellungen -> Geräte & Dienste** und klicke auf **Integration hinzufügen**.
2. Suche nach **Battery Sensor for G Hub**.
3. Trage die IP-Adresse oder den Hostnamen deines Windows-PCs ein. Die Verbindung wird direkt getestet und deine Geräte erscheinen automatisch.
4. Über das Drei-Punkte-Menü (**Neu konfigurieren**) kannst du später jederzeit die IP ändern, ohne Verlauf oder Entitäten zu verlieren. Über **Konfigurieren** lassen sich Ports, Abfrageintervall und der HTTP-Fallback anpassen.

---

## 📝 License & Disclaimer

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

**Disclaimer:** This is an unofficial, community-driven project. It is not affiliated with, endorsed by, authorized by, or in any way officially connected to Logitech International S.A. or any of its subsidiaries. "Logitech" and "G Hub" are registered trademarks of their respective owners. Everything is provided as-is, without any guarantees.

## 🙏 Acknowledgments

A huge thank you to the developers behind **LGSTrayBattery**, which makes the robust HTTP fallback mechanism of this integration possible:

* **[@andyvorld](https://github.com/andyvorld)** for creating the [original LGSTrayBattery](https://github.com/andyvorld/LGSTrayBattery) project.
* **[@die-katze](https://github.com/gratis-katze)** for the enhanced and maintained [LGSTrayBattery fork](https://github.com/gratis-katze/LGSTrayBattery).
