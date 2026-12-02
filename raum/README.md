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

Barrierefreiheit: Felder tragen `role="textbox"`, Name (`aria-labelledby`), `aria-describedby` auf den Fehlertext und
`aria-invalid` bei Fehlern, das Passwortfeld zusätzlich die Rollenbeschreibung „Passwortfeld“. Eine unsichtbare
Statusmeldung (`aria-live`) sagt Zeichen, Löschen und Cursor an, beim Passwort nur die Anzahl. Die Tastatur ist eine
Werkzeugleiste mit Roving Tabindex (ein Tab-Stopp, Pfeile, Home/Ende, Enter/Leertaste drücken, Escape schließt und
führt den Fokus ins Feld zurück). Am Feld öffnen Enter, Leertaste oder Pfeil nach unten die Tastatur. Der Fokusring
erscheint nur bei Bedienung per Tastatur (`:focus-visible`), Touch bleibt unverändert. Tasten und Felder sind
mindestens 44 px groß, Texte erreichen WCAG AA (4,5:1), Ränder und Fokusring 3:1 (Prüfung im Browser-Test).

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
Token dauerhaft verloren: in Saga unter „Einstellungen › Verbindungen › Raumdisplays“ das alte Display entfernen, auf dem Gerät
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

## Sprachkette

Das Display hört auf ein Wake Word, erkennt die Äußerung lokal und schickt nur den **Text** an Saga
(`POST /api/raum/v1/sprache`). Die Antwort spricht es lokal und zeigt sie mit Karten an. Beteiligt sind drei Prozesse
mit getrennten Rechten:

| Prozess | Benutzer | Darf | Darf nicht |
|---|---|---|---|
| `saga-raum-audio` (User-Dienst in der Sitzung des Kiosk-Benutzers) | Kiosk-Benutzer | PipeWire: `arecord`/`aplay` (16 kHz mono S16), PCM über `/run/saga-raum-rechner/audio.sock` | Netz (`PrivateNetwork`, nur `AF_UNIX`), Token, Dateien schreiben |
| `saga-raum-rechner` (Systemdienst, Paket `saga-raum-rechner`) | `saga-raum-rechner` | Wake Word, Ende der Äußerung, Whisper, Piper; Modelle lesen | Netz (`PrivateNetwork`, nur `AF_UNIX`), Token, `/home`, Schreibstellen |
| `saga-raum` | `saga-raum` | Token, HTTPS zu Saga, Oberfläche; steuert den Rechner über `/run/saga-raum-rechner/steuer.sock` | Mikrofon (bekommt kein Audio, außer beim freigegebenen Rückfall unten) |

Die Sockets legt systemd an (`saga-raum-rechner-audio.socket`: Gruppe `saga-raum-audio`, `0660`;
`saga-raum-rechner-steuer.socket`: Gruppe `saga-raum`, `0660`). Der Rechner prüft zusätzlich den Absender
(`SO_PEERCRED`): Steuerung nur vom Benutzer `saga-raum`, Audio nur von Mitgliedern von `saga-raum-audio`. Das Mikrofon
ist nur offen, solange `saga-raum` verbunden, gekoppelt und nicht gesperrt ist.

**Datenschutz:** Audio und erkannter Text bleiben im Arbeitsspeicher; keine Dateien, kein Mitschnitt. Ins Journal
kommen nur Zustände, Fehlertypen und die Antwortzeit (`Sprachantwort 3.66 s nach Satzende (Stille …, Erkennung …,
Saga …, Ausgabe …)`), nie Text.

**Rückfall:** Gibt Saga die Spracherkennung für dieses Display frei (`GET /api/raum/v1/hoeren`, geprüft alle 10 min),
schickt `saga-raum` die Aufnahme als WAV an `POST /api/raum/v1/hoeren` statt sie lokal zu erkennen. Scheitert das,
erkennt der Rechner lokal.

**Selbsthören:** Während der eigenen Ausgabe und 0,3 s danach verwirft der Rechner das Mikrofon und setzt das Wake Word
danach zurück. Echo-Unterdrückung (PipeWire echo-cancel) ist nicht eingerichtet; Reden während der Ausgabe
unterbricht sie deshalb nicht.

**`MemoryDenyWriteExecute`** fehlt nur in der Unit des Rechners: CTranslate2 (faster-whisper) erzeugt mit oneDNN zur
Laufzeit Maschinencode und bricht mit `MemoryDenyWriteExecute=yes` ab. `saga-raum` und der Audio-Helfer behalten es.

### Einrichten

```
dnf install ./saga-raum-<v>.noarch.rpm ./saga-raum-rechner-<v>.x86_64.rpm
sh raum/tools/modelle-laden.sh /var/lib/saga-raum-modelle     # oder die Dateien aus data/modelle.sha256 anders hinlegen
chmod -R a+rX /var/lib/saga-raum-modelle                      # root gehoert alles, der Rechner liest nur
systemctl enable --now saga-raum-rechner-audio.socket saga-raum-rechner-steuer.socket saga-raum-rechner.service
usermod -aG saga-raum-audio <kiosk-benutzer>
systemctl --user -M <kiosk-benutzer>@ enable saga-raum-audio.service
# Gruppe wirkt erst in einer neuen Sitzung des Kiosk-Benutzers (mit Linger: user@<uid>.service neu starten)
```

Modelle (Standard `/var/lib/saga-raum-modelle`, Prüfsummen in `/usr/share/saga-raum/modelle.sha256`; jede Datei wird
vor dem Laden geprüft, eine Datei ohne passende Summe wird nicht geladen):

- `whisper/base/` – faster-whisper base (int8, Beam 1, feste Sprache, VAD-Filter)
- `piper/de_DE-thorsten-medium.onnx` (+ `.onnx.json`) – Stimme Deutsch
- `wach/hey_jarvis_v0.1.onnx`, `wach/melspectrogram.onnx`, `wach/embedding_model.onnx` – openWakeWord (Testmodell)

**Stimmen je Sprache (Stimmen-Slots):** Für jede Sprache außer Deutsch gibt es einen Ordner
`/var/lib/saga-raum-modelle/stimmen/<sprache>/` (`en`, `es`, `ru`, `th`). Mitgeliefert wird nur die deutsche Stimme;
eine weitere legst du selbst ab – genau **eine** Piper-Stimme je Ordner, die `.onnx` und daneben ihre `.onnx.json`.
Achte auf die Lizenz der Stimme (manche sind nur für nicht-kommerzielle Nutzung freigegeben, Saga liefert keine davon
aus). Danach die Prüfsummen eintragen und den Rechner neu starten:

```
cd /var/lib/saga-raum-modelle
install -d -m 0755 stimmen/th
cp <pfad>/th_TH-<name>.onnx <pfad>/th_TH-<name>.onnx.json stimmen/th/
chmod -R a+rX stimmen
sha256sum stimmen/th/th_TH-<name>.onnx stimmen/th/th_TH-<name>.onnx.json >> /etc/saga-raum/modelle.sha256
systemctl restart saga-raum-rechner
journalctl -u saga-raum-rechner -b | grep Stimme      # "stimme_th geladen", "Stimmen de, th"
```

Der Rechner lädt eine Stimme nur, wenn beide Dateien eine passende Prüfsumme haben, die `.onnx.json` ein JSON-Objekt
mit `audio.sample_rate` ist und – wenn sie eine Sprache angibt (`language`, `espeak.voice`) – genau die Sprache des
Ordners. Liegen mehrere `.onnx` im Ordner, lädt er keine. Statt des Ordners geht auch ein fester Pfad in `raum.toml`
(`[sprache] stimme_th = "piper/…onnx"`, relativ zu `modelle`). Andere Formate als Piper lädt der Rechner nicht.

**Keine Stimme für die Sprache:** Die deutsche Stimme liest nie Text einer anderen Sprache. Saga antwortet trotzdem in
der eingestellten Sprache; das Display sagt dann auf Deutsch „Für Thai habe ich noch keine Stimme – die Antwort steht
auf dem Display.“ und zeigt die Antwort 30 s lang als Text (Thai-Schrift: Paket `google-noto-sans-thai-vf-fonts`, das
RPM zieht es über `font(notosansthai)`). Eigene Meldungen des Displays (offline, gesperrt, Timer) sind Deutsch.

**Sprache:** Erkennungs- und Antwortsprache stellt der Besitzer in Saga je Display ein (Einstellungen › Verbindungen ›
Raumdisplays; „automatisch“ = Sprache seines Kontos). `saga-raum` übernimmt sie mit jedem `/zustand` (höchstens 30 s
Verzug) und meldet sie dem Rechner. `[sprache] sprache` in `raum.toml` gilt nur, solange Saga keine Sprache liefert
(älterer Server); ist Saga nicht erreichbar, bleibt die zuletzt gemeldete.

Einstellungen in `[sprache]` von `/etc/saga-raum/raum.toml` (Vorlage `data/raum.toml.example`). Status-Pille: grüner
Punkt = Mikrofon bereit, pulsierend = hört zu, leerer Ring = Mikrofon aus (Grund im Tooltip: kein Rechner, kein
Helfer, Modelle laden, nicht aktiv).

## Bauen

```
sh raum/build-rpm.sh        # Fedora/AlmaLinux: dnf install -y rpm-build python3 systemd-rpm-macros
```

Das RPM bringt die systemd-Unit (eigener Benutzer `saga-raum`, `ProtectSystem=strict`, `NoNewPrivileges`, einzige
Schreibstelle `/var/lib/saga-raum`) und hängt von `python3-aiohttp`, `python3-cryptography` und `python3-qrcode` ab.
Danach: `systemctl enable --now saga-raum`.

```
sh raum/build-rechner-rpm.sh   # x86_64, braucht zusaetzlich python3.13; laedt die Wheels aus rechner-requirements.txt (SHA-256)
```

`saga-raum-rechner` bringt die Bibliotheken (numpy, onnxruntime, ctranslate2, faster-whisper, tokenizers, piper-tts)
unter `/usr/lib64/saga-raum-rechner/`, die Units und den Benutzer. Nicht dabei: `av`, `huggingface_hub` und das Paket
`openwakeword` (der Rechner nutzt nur dessen Modelle). Gebaut wird in einem Container, nicht auf dem Display.

Die Vergleichssymbole (`saga_raum/ui/siegel/`, Farbe Smaragd) stammen aus dem Saga-Server (`static/siegel/`,
eigens für Saga gestaltet, AGPL-3.0 wie Saga und diese Apps).

## Tests

```
cd raum
python3 -m pytest tests/                          # gegen die Server-Attrappe tests/attrappe.py (Sprache: numpy)
RAUM_MODELLE=/var/lib/saga-raum-modelle RAUM_WAKE_WAV=<16-kHz-wav> python3 -m pytest tests/test_sprache.py -k openwakeword
sh tests/browser/lauf.sh                           # Playwright (Tastatur, Ansichten); SHOTS=<ordner> für Screenshots
```

Die Tests brauchen `aiohttp`, `cryptography` und `qrcode` (bzw. `segno`), die Browser-Tests zusätzlich Node mit
`playwright-core` und Chromium. Sie benutzen nur 127.0.0.1 und die Ports 9021–9028.
