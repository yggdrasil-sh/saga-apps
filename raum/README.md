# saga-raum – Dienst für das Saga-Raumdisplay

`saga-raum` läuft auf dem Raumdisplay (z. B. ein Tablet in der Küche im Kiosk-Betrieb) als systemd-Dienst unter
einem eigenen Benutzer. Er

- koppelt das Display per QR-Code mit einem Saga-Konto. Das Display zeigt dazu einen Code (z. B. `K7Q-4MX`) und vier
  Vergleichssymbole. Die Symbole berechnet es selbst aus seinem eigenen Schlüssel (Spezifikation v1 in
  `saga/raum_koppeln.py` im Server-Repo), nie aus einer Antwort des Servers.
- ist der **einzige Träger von Geheimnissen**: Ed25519-Schlüssel der Kopplung und `sgr_`-Token. Gespeichert werden sie
  mit `systemd-creds --user` (an den Dienst-Benutzer gebunden, TPM2 wenn vorhanden), sonst als Datei mit `0600`.
- spricht HTTPS **nur** mit der eingestellten Saga-Adresse (System-Zertifikate, keine Weiterleitungen, keine Proxys
  aus der Umgebung, keine Cookies) und nur mit der Raum-API `/api/raum/v1/`.
- liefert die Oberfläche (HTML/JS in `saga_raum/ui/`) unter `http://127.0.0.1:<port>/` aus. Zustände kommen über einen
  WebSocket, Aktionen per POST. Der Browser hält **kein** Token.

Ansichten: Einrichten (Saga-Adresse, optional WLAN), Koppeln (QR, Code, Symbole), „Gekoppelt mit *Name*“ mit
„Das bin ich nicht – trennen“, Ruhezustand (Uhr, Termine, offene Listeneinträge mit Abhaken und Rückgängig, Platz für
Szenen), Gesperrt und Offline (Uhr und Timer laufen weiter).

Alle Eingabefelder nutzen eine eigene Bildschirmtastatur (`saga_raum/ui/tastatur.js`, Layouts als JSON in
`saga_raum/ui/tastatur/`, Stufe 1: Deutsch QWERTZ). Es gibt keine `<input>`-Felder: kein System-Keyboard, keine
Vorschläge, keine Passwort-Speicherung. Passwortfelder sind verborgen, auch das zuletzt getippte Zeichen wird nicht
eingeblendet. Die Rücktaste löscht ein ganzes Graphem.

## Verhalten bei Fehlern

| Antwort von Saga | Display |
|---|---|
| 401 `raum_entkoppelt` | Token löschen, neu koppeln (der einzige Fall, in dem das Token gelöscht wird) |
| 403 `raum_gesperrt`, `raum_konto_gesperrt`, `raum_nicht_erlaubt` | Token bleibt, Anzeige „gesperrt“, neue Prüfung mit wachsendem Abstand und Zufallsanteil (bis 10 min) |
| 401 `raum_anmeldung_fehlt` oder unbekanntes 401 | wie gesperrt (Hinweis), Token bleibt |
| Netz, TLS, 5xx, Weiterleitung | Anzeige „Saga nicht erreichbar“, neuer Versuch mit wachsendem Abstand (bis 2 min) |

`/zustand` wird alle 30 s abgefragt und sofort nach jeder eigenen Aktion, `hallo` mit der App-Version beim Start.

**Token vorhanden, aber nicht lesbar** (z. B. TPM zurückgesetzt, System neu installiert, Datei von einem anderen Gerät
kopiert): Das Display koppelt sich bewusst **nicht** neu, damit ein nur vorübergehend unlesbares Token (TPM beim Booten
noch nicht bereit) nicht überschrieben wird. Es bleibt in der Startansicht und versucht alle 30 s erneut zu lesen. Ist das
Token dauerhaft verloren: in „Meine Raumdisplays“ das alte Display entfernen, auf dem Gerät
`/var/lib/saga-raum/token.cred` (ohne systemd-creds: `token.geheim`) löschen und `systemctl restart saga-raum` – danach startet die Kopplung neu.

## Konfiguration

`/etc/saga-raum/raum.toml` (Vorlage: `data/raum.toml.example`):

- `[saga] adresse`: feste Saga-Adresse (nur `https`). Leer: Eingabe im Einrichtungsassistenten
  (gespeichert in `/var/lib/saga-raum/einstellungen.json`).
  Am besten dieselbe Adresse wie `BASE_URL` des Servers: Der QR-Code führt das Handy genau zu dieser Adresse, sie muss
  also auch vom Handy aus erreichbar sein (Zertifikat, Anmeldung). Sonst auf dem Handy `<BASE_URL>/raum/koppeln`
  öffnen und den Code von Hand eingeben.
- `[oberflaeche] port`: Port der lokalen Oberfläche (Standard 8790, nur 127.0.0.1).
- `[geheimnisse] speicher`: `auto` (Standard), `systemd-creds` oder `datei`.
- `[wlan] befehl`: Andockstelle für die Kiosk-Einrichtung. Das Programm bekommt die SSID als Argument und das
  Passwort auf stdin. Ohne Eintrag gibt es keinen WLAN-Schritt.

Der Kiosk-Browser öffnet `http://127.0.0.1:8790/`. Die lokale Schnittstelle nimmt nur Anfragen mit `Host`
`127.0.0.1:<port>` bzw. `localhost:<port>` an, POST und WebSocket nur mit passendem `Origin` (Schutz gegen fremde
Webseiten und DNS-Rebinding). CORS gibt es nicht.

### Grenzen der lokalen Schnittstelle

Host- und Origin-Prüfung schützen vor Webseiten im Browser. Lokale Prozesse und Benutzer auf dem Gerät können die
Schnittstelle trotzdem ansprechen und Aktionen auslösen (Liste abhaken, trennen). Das Kiosk-Gerät sollte daher ohne
weitere Benutzerkonten betrieben werden. Der QR-Link zeigt immer auf die konfigurierte Saga-Adresse;
den Link des Servers (`BASE_URL`) übernimmt das Display nicht, eine Abweichung steht nur als Hinweis im Log.

## Bauen

```
sh raum/build-rpm.sh        # Fedora/AlmaLinux: dnf install -y rpm-build python3 systemd-rpm-macros
```

Das RPM bringt die systemd-Unit (eigener Benutzer `saga-raum`, `ProtectSystem=strict`, `NoNewPrivileges`, einzige
Schreibstelle `/var/lib/saga-raum`) und hängt von `python3-aiohttp`, `python3-cryptography` und `python3-qrcode` ab.
Danach: `systemctl enable --now saga-raum`.

Die Vergleichssymbole (`saga_raum/ui/siegel/`, Farbe Smaragd) stammen aus dem Saga-Server (`static/siegel/`,
eigens für Saga gestaltet, AGPL-3.0 wie Saga und diese Apps).

## Tests

```
cd raum
python3 -m pytest tests/test_raum.py               # gegen die Server-Attrappe tests/attrappe.py
sh tests/browser/lauf.sh                           # Playwright (Tastatur, Ansichten); SHOTS=<ordner> für Screenshots
```

Die Tests brauchen `aiohttp`, `cryptography` und `qrcode` (bzw. `segno`), die Browser-Tests zusätzlich Node mit
`playwright-core` und Chromium. Sie benutzen nur 127.0.0.1 und die Ports 9021–9026.
