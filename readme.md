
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
- BOOL- und numerische Symbole verwenden ADS-On-Change-Notifications, sofern der Zieltyp dies unterstützt
- Polling bleibt als Fallback für nicht notification-fähige Symbole und zur Verbindungsprüfung verfügbar; das Intervall ist einstellbar (Standard: 30 Sekunden)
- Schreibzugriff ist pro BOOL- oder numerischem Symbol separat freizugeben; Werte werden gegen den PLC-Datentyp geprüft

## PLC-Symbole: Umfang und Diagnose

Die Integration fragt mit `pyads.Connection.get_all_symbols()` die vom ADS-Ziel bereitgestellten Symbole ab. In der Einrichtung werden derzeit folgende skalare PLC-Typen angeboten:

- BOOL
- BYTE, SINT, USINT, WORD, INT, UINT, DWORD, DINT, UDINT, LWORD, LINT, ULINT
- REAL und LREAL
- STRING und WSTRING, auch mit Längenangabe

Arrays, Strukturen/UDTs, Enum-Typen sowie Zeit- und Datums-Typen wie TIME, TOD und DT werden derzeit nicht angeboten. Arrays und Strukturen benötigen eine eigene Abbildung; bei Enum- und Zeittypen muss die Konvertierung noch ergänzt werden.

Um zu prüfen, ob ein Symbol vom ADS-Ziel geliefert oder erst von der Integration herausgefiltert wird, kann die pyads-Symbolliste separat ausgegeben werden (im venv mit pyAds installiert):

```sh
./bin/python diagnose_ads_connection.py --host <PLC-IP> --ams-net-id <AMS-NET-ID> --symbols --limit 1000
```

Ist das Symbol in dieser Ausgabe enthalten, aber nicht in der Home-Assistant-Auswahl, wird sein Typ derzeit von der Integration nicht unterstützt. Fehlt es auch in der pyads-Ausgabe, stellt das Ziel es nicht über den ADS-Symbol-Upload bereit. Im PLC-Projekt können Symbole unter anderem mit den Attributen [`hide`](https://infosys.beckhoff.com/content/1033/tc3_plc_intro/2529654667.html) und `hide_all_locals` verborgen werden.