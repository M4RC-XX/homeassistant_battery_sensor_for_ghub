![Version](https://img.shields.io/github/v/release/M4RC-XX/homeassistant_battery_sensor_for_ghub?style=for-the-badge)
![Downloads](https://img.shields.io/github/downloads/M4RC-XX/homeassistant_battery_sensor_for_ghub/total?style=for-the-badge)
![Contributors](https://img.shields.io/github/contributors/M4RC-XX/homeassistant_battery_sensor_for_ghub?style=for-the-badge)
[![hacs_badge](https://img.shields.io/badge/HACS-Default-41BDF5.svg?style=for-the-badge)](https://github.com/hacs/integration)
<br>
<p align="center">
  <img src="https://raw.githubusercontent.com/M4RC-XX/homeassistant_battery_sensor_for_ghub/main/images/logo.png" width="100" height="100" alt="G Hub Battery Sensor Logo">
</p>

# Battery Sensor for G Hub (Unofficial)

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> [!TIP]
> **Deutschsprachige Anleitung:** Eine deutsche Version dieser Dokumentation findest du [weiter unten](#-deutsche-anleitung).

An unofficial but powerful Home Assistant integration for Logitech devices managed by G Hub. Monitor your peripherals' battery levels, estimated remaining runtimes, and charging states directly from your smart home dashboard.

## ✨ Features

* **Auto-Discovery:** Automatically finds, names, and registers all connected wireless peripherals (Mice, Keyboards, and Headsets).
* **Precise Battery Metrics:** Live updates for battery percentages (`%`) pulled directly from the device firmware.
* **Estimated Runtime Tracking:** Dynamic sensors displaying the estimated hours remaining based on your current power consumption.
* **Charging Status:** Native binary entity mapping (`battery_charging`) to show instantly when a charging cable is attached.
* **Hybrid Architecture (Push & Fallback):** Uses persistent WebSockets for instant local push updates. If the WebSocket drops, it seamlessly falls back to a robust HTTP polling system via LGSTrayBattery to ensure your entities never go "unavailable".
* **State Restoration:** Elegantly remembers and freezes the last known battery states when your PC goes to sleep or is turned off.
* **Clean Device Architecture:** Neatly groups all individual sensors under dedicated device cards (e.g., "Logitech G915") rather than a scattered list.

---

## 🛠️ Prerequisites

To achieve a bulletproof connection, this integration uses a hybrid approach: It talks to the native G Hub API via WebSockets (Port 9010) and uses **LGSTrayBattery** (Port 12321) as an HTTP fallback.

1. Ensure <a href="https://github.com/gratis-katze/LGSTrayBattery">**LGSTrayBattery**</a> is running on your PC.
2. Check your LGSTrayBattery `appsettings.toml` and ensure `[HTTPServer]` block is correct.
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
1. Download the latest release archive.
2. Extract the contents and copy the `ghub_battery` directory into your Home Assistant `<config_dir>/custom_components/` path.
3. **Restart** Home Assistant.

---

## ⚙️ Configuration

1. Go to **Settings -> Devices & Services**.
2. Click **Add Integration** in the bottom-right corner.
3. Search for **Battery for G Hub**.
4. Enter the static IPv4 address of your Windows PC when prompted.
5. Click Submit. 
6. *Note:* Trigger your devices (e.g., turn your headset off/on or attach a charging cable) to fire the initial API events. Your devices will instantly build out their entities inside the dashboard.

---

## 🇩🇪 Deutsche Anleitung

### Voraussetzungen
Um eine absolut ausfallsichere Verbindung zu gewährleisten, nutzt diese Integration einen Hybrid-Ansatz: Native G Hub WebSockets (Port 9010) für sofortige Push-Updates und **LGSTrayBattery** (Port 12321) als HTTP-Fallback.

1. Stelle sicher, dass <a href="https://github.com/gratis-katze/LGSTrayBattery">**LGSTrayBattery**</a> auf deinem PC läuft.
2. Prüfe in der `appsettings.toml` von LGSTrayBattery, ob der `[HTTPServer]` Block korrekt ist.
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

### Installation
Füge dieses Repository als "Benutzerdefiniertes Repository" in HACS (Kategorie: Integration) mit der URL `https://github.com/M4RC-XX/homeassistant_battery_sensor_for_ghub` hinzu, lade es herunter und starte Home Assistant zwingend neu.

### Einrichtung
Gehe auf **Einstellungen -> Geräte & Dienste** und klicke auf **Integration hinzufügen**. Suche nach **Battery for G Hub**. Trage dort die IP-Adresse deines Windows-PCs ein. 
*Hinweis:* Schalte deine Peripheriegeräte nach der Einrichtung kurz aus und wieder ein (oder stecke das Ladekabel an), um den initialen Datenstrom zu triggern. Die Geräte und Entitäten erscheinen sofort automatisch.

---

## 📝 License & Disclaimer

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.

**Disclaimer:** This is an unofficial, community-driven project. It is not affiliated with, endorsed by, authorized by, or in any way officially connected to Logitech International S.A. or any of its subsidiaries. "Logitech" and "G Hub" are registered trademarks of their respective owners. Everything is provided as-is, without any guarantees.

## 🙏 Acknowledgments

A huge thank you to the developers behind **LGSTrayBattery**, which makes the robust HTTP fallback mechanism of this integration possible:

* **[@andyvorld](https://github.com/andyvorld)** for creating the [original LGSTrayBattery](https://github.com/andyvorld/LGSTrayBattery) project.
* **[@die-katze](https://github.com/gratis-katze)** for the enhanced and maintained [LGSTrayBattery fork](https://github.com/gratis-katze/LGSTrayBattery).