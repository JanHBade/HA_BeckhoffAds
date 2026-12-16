
# Home Assitant Integration für Beckhoff ADS

Version with new GUI of https://github.com/marcinwadon/beckhoff_ads

Home Assistants native Konfigurationsdialoge werden genutzt

Für die Zugriffe wird pyAds genutzt: https://pyads.readthedocs.io/en/latest/index.html

## Vorraussetzungen

- IPC with runnig PLC Project

## Funktionen

- Scannen vom Netzwerk nach Ads Zielen
    - Ports unter https://infosys.beckhoff.com/content/1031/tc3_ads_intro/115824651.html?id=5265522666349586466 beachten
    - Fallback zur man. Konfiguration
- Konfiguration von pyAds für das Ziel
    - TC2 Port 801, TC3 Port 851, und frei einstellbar
- Auslesen der Symbolinformationen
    - Möglichkeit die Liste zu filtern
- Für jedes Symbol
    - Schreib und/oder Lesezugriff
    - Datentyp aus dem Symbol lesen