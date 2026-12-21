
# Home Assitant Integration für Beckhoff ADS

Version with new GUI of https://github.com/marcinwadon/beckhoff_ads

Home Assistants native Konfigurationsdialoge werden genutzt

Für die Zugriffe wird pyAds genutzt: https://pyads.readthedocs.io/en/latest/index.html

## Vorraussetzungen

- IPC with runnig PLC Project
- Auf dem IPC: ![Ads Route](AdsRoute.png)

## Aktueller Stand

- Manuelle Konfiguration eines ADS-Ziels mit Verbindungstest
- Auswahl unterstützter skalarer PLC-Symbole beim Einrichten
- BOOL-Symbole werden als Ein/Aus-Entitäten, numerische und Textsymbole als Sensoren angelegt
- BOOL- und numerische Symbole verwenden ADS-On-Change-Notifications, sofern der Zieltyp dies unterstützt
- Polling bleibt als Fallback für nicht notification-fähige Symbole und zur Verbindungsprüfung verfügbar; das Intervall ist einstellbar (Standard: 30 Sekunden)
- Schreibzugriff ist pro BOOL- oder numerischem Symbol separat freizugeben; Werte werden gegen den PLC-Datentyp geprüft

## PLC-Symbole: Umfang und Diagnose

Die Integration fragt mit `pyads.Connection.get_all_symbols()` die vom ADS-Ziel bereitgestellten Symbole ab. In der Einrichtung werden derzeit folgende skalare PLC-Typen angeboten:

- BOOL
- BYTE, SINT, USINT, WORD, INT, UINT, DWORD, DINT, UDINT, LWORD, LINT, ULINT
- REAL und LREAL
- STRING und WSTRING, auch mit Längenangabe

Arrays und Strukturen/UDTs werden nicht als zusammengesetzte Gesamtwerte angeboten. Die Integration liest zusätzlich die ADS-Datentypinformationen und löst Arrays sowie Struct-Felder rekursiv auf. Unterstützte skalare Blattwerte werden einzeln zur Auswahl angeboten, auch wenn ADS nur das Array oder die Struktur als Gesamtsymbol liefert. Bei `ARRAY [0..3] OF stPower` entstehen beispielsweise separate Pfade für die skalaren Felder jedes Elements. Enum-Typen sowie Zeit- und Datums-Typen wie TIME, TOD und DT werden derzeit nicht angeboten; dafür muss die Konvertierung noch ergänzt werden.

Mit `--symbols` wird die rohe ADS-Symbolliste ausgegeben. `--ha-symbols` verwendet dieselbe Erkennung wie der Home-Assistant-Konfigurationsdialog und zeigt die tatsächlich auswählbaren skalaren Symbole und aufgelösten Felder. Beide CSV-Ausgaben sind optional (pyads muss im venv installiert sein):

```sh
./bin/python diagnose_ads_connection.py --host <PLC-IP> --ams-net-id <AMS-NET-ID> --symbols --ha-symbols --limit 1000 --symbols-csv plc_symbols.csv --ha-symbols-csv ha_symbols.csv
```

Die rohe CSV enthält ADS-Metadaten; die HA-CSV enthält genau die Symbolpfade und Typen, die der Konfigurationsdialog anbietet. Fehlt ein Symbol auch in der rohen pyads-Ausgabe, stellt das Ziel es nicht über den ADS-Symbol-Upload bereit. Im PLC-Projekt können Symbole unter anderem mit den Attributen [`hide`](https://infosys.beckhoff.com/content/1033/tc3_plc_intro/2529654667.html) und `hide_all_locals` verborgen werden.