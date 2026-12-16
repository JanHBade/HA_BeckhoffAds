
# Home Assitant Integration für Beckhoff ADS

Version with new GUI of https://github.com/marcinwadon/beckhoff_ads

Home Assistants native Konfigurationsdialoge werden genutzt

Für die Zugriffe wird pyAds genutzt: https://pyads.readthedocs.io/en/latest/index.html

## Vorraussetzungen

- IPC with runnig PLC Project

## Aktueller Stand

- Manuelle Konfiguration eines ADS-Ziels mit Verbindungstest
- Auswahl unterstützter skalarer PLC-Symbole beim Einrichten
- BOOL-Symbole werden als Ein/Aus-Entitäten, numerische und Textsymbole als Sensoren angelegt
- Das Abfrageintervall ist einstellbar (Standard: 30 Sekunden)
- Schreibzugriff ist pro BOOL- oder numerischem Symbol separat freizugeben; Werte werden gegen den PLC-Datentyp geprüft