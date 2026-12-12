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
„Das bin ich nicht – trennen“, Ruhezustand (Uhr, Termine, offene Listeneinträge mit Abhaken und Rückgängig, Kacheln für
Home Assistant), Gesperrt und Offline (Uhr und Timer laufen weiter).

Home Assistant (3082): Das Display fragt `/zustand?kann=ha` ab. Saga (ab 2962) liefert dann die für dieses Display
freigegebenen Aktionen und Anzeigen (nie Token, Adresse oder Entität); ältere Server ignorieren den Parameter, dann bleibt
alles wie bisher. Aktionen und Anzeigen stehen in der Kachel „Zuhause“ des Rasters (3086, Lage seit 3089/3027 aus dem
Layout, Standard rechts unten): sichtbare Überschrift „Zuhause“ wie die anderen Karten, so viele HA-Kacheln je Reihe, wie
die Kachel Felder breit ist (2 Felder: zwei, 4 Felder: vier), darüber scrollt nur die Kachel. Sichtbar sind nur ganze
Reihen (die Reihenhöhe füllt den Platz, mind. 72 px), was darunter liegt, steht als „+N weitere“ im Kopf
(3216: passt unter dem Player keine ganze Reihe, ist das Raster ausgeblendet und alle Kacheln zählen dazu); Name, Zustand und Wert
stehen in derselben Schrift (Grundschrift des Themes). Ohne Einträge siehe „Leere Zuhause-Kachel“ unten. Aktionen sind Knöpfe mit Symbol je Domain (`art`: Licht, Szene, Musik, Schalter, sonst neutral) und Name;
mit Zustand aus HA (`zustand`) zeigen sie „An“/„Aus“ bzw. „Spielt“/„Pausiert“, „an“ leuchtet im Akzent des Themes.
Anzeigen sind keine Knöpfe: Symbol, Name und Wert (mit dem Zustand-Takt aktualisiert; `media_player` ehrlich: „Aus“,
„Nichts läuft“, „Spielt“, „Pausiert“, „Nicht verfügbar“). Ältere Server ohne `art`/`zustand`: neutrales Symbol und die
Wirkung als zweite Zeile wie bisher. Ein Tipp geht an den lokalen Dienst (`POST /api/aktion`, Ursprungsprüfung wie alle
schreibenden Aufrufe); der schickt nur eine id aus dem letzten `/zustand` an `POST /api/raum/v1/ha/aktion`, sperrt
dieselbe Aktion danach 1 s (zweites Fenster) und fragt `/zustand` sofort und 3 s später noch einmal ab. Während der
Anfrage steht „schaltet …“ und der Knopf ist gesperrt; danach zeigt er den erwarteten Zustand (`zustand_erwartet` der
Antwort, sonst aus der Wirkung), bis `/zustand` ihn bestätigt (erwartet „on“: jeder Zustand außer aus/nicht verfügbar)
oder 10 s vergangen sind; ein anderer Wert dazwischen überschreibt ihn nicht (Szenen: 2,5 s Haken). Ein Fehler
zeigt den Satz von Saga und den alten Zustand. Liefert Saga ein Rückgängig-Token (Gegen-Aktion freigegeben), bietet der
Hinweis „Rückgängig“ an, über denselben Weg wie bei Listen. Wie Saga höchstens 20 Aktionen und 12 Anzeigen.

Jetzt läuft (3051): Mit `kann=ha,medien` liefert Saga `medien` - die für dieses Display freigegebenen Mediaplayer (Kennung der Freigabe,
nie die Entität) mit Titel, Künstler bzw. Serie/Folge, App, Fortschritt, Cover-Kennung und `funktionen` (aus `supported_features`).
Die Karte steht in der Kachel „Zuhause“: der aktive Player (spielt/pausiert) groß mit Cover, Fortschritt (läuft am Display weiter)
und Knöpfen (nur gemeldete Funktionen), weitere als kleine Zeilen, aus/bereit ruhig, nicht verfügbar ausgegraut. Spielt ein Player
und „Zuhause“ ist im Layout ein Feld hoch, nimmt es dem Nachbarn darüber (gleiche Spaltenspanne, ≥ 2 Felder hoch) ein Feld ab;
sonst oder in zu kleinen Kacheln (Container-Abfrage) bleiben Titel und Abspielen/Pause. Knöpfe gehen an den lokalen Dienst
(`POST /api/medien_befehl {id, befehl}`, nur ids und Befehle aus dem letzten `/zustand`), das Cover holt der Dienst bei Saga und
liefert es unter `GET /api/medien/<id>/cover?v=<Kennung>` (ohne Origin-Kopf wie ein `<img>`, Host-Prüfung und CORP bleiben).
Vollwertiger Player (3128, `ui/player.js`): `kann` (zurueck, weiter, spulen, zufall, wiederholen, lautstaerke), `zufall`, `wiederholen`, `deckel` und
`als_naechstes` aus `/zustand`; Befehle mit Wert über `POST /api/medien_befehl {id, befehl, wert}` (spulen: Sekunden, zufall: bool,
wiederholen: aus|alle|titel, lautstaerke: 0..1; nur, was `kann` nennt). Sprache („Zeig den Player“, „Player schließen“, „Vollbild lassen“)
kommt als `client_actions` `{art: "player", aktion}` und steht im Schnappschuss als `player_befehl {n, aktion}`.
Player-Karussell (3191): EINE Player-Kachel, durch die man nach links/rechts wischt (dazu Pfeile ‹ › und Punkte, mit einem Player
keins davon). Reihenfolge stabil: der eigene Lautsprecher (`eigen: true` aus `/zustand`) zuerst, dann wie Saga liefert. Vorne steht
nach Vorrang: spielt der eigene, er; sonst ein anderer, der spielt; sonst der eigene (letzter Stand, soweit Saga ihn meldet; Play
setzt fort). Nach eigenem Wischen/Tippen gilt die Wahl 30 s nach der letzten Berührung, ein offenes Vollbild hält den Player fest.
Vollbild und „Zeig den Player“ zeigen immer den Player, der in der Kachel sichtbar ist (`player.js` `sichtbarId`/`aktuell`).
Ältere Server ohne `eigen`: ohne eigenen Vorrang (spielt vor pausiert vor dem ersten).
Bibliothek (3192, `ui/bibliothek.js`): In der Vollansicht steht links „Jetzt läuft“, rechts die Bibliothek (Reiter Playlists · Alben · Künstler ·
Titel · Als Nächstes, Suche über die Bildschirmtastatur, Künstler → Alben → Titel mit Zurück). Nur mit `bibliothek: true` im Player aus
`/zustand?kann=…,bibliothek`; ohne (älterer Server, Player ohne Music Assistant) bleibt das Vollbild mit der Spalte „Als Nächstes“. Die Seite kennt nur
Kennungen (`k`, 16 Hex) aus Antworten von Saga; der lokale Dienst reicht nur durch: `POST /api/bibliothek {id, k?}`, `POST /api/bibliothek_suche {id, q}`,
`POST /api/bibliothek_spielen {id, k, enqueue: play|next}` (alle mit Origin, nur id und `k` der letzten Antworten) und `GET /api/bibliothek/<id>/bild?k=`
(ohne Origin wie ein `<img>`, Bilder nur im Arbeitsspeicher: 90 Stück, 12 MiB). Lange Listen: nur die sichtbaren Zeilen im DOM (virtuell), Cover
erst nach 120 ms und nur, wenn die Zeile noch da ist. Echter Touch: die Liste scrollt der Browser (`touch-action: pan-y`, kein Pointer-Capture); gespielt
wird nur über `click` nach einem sauberen Tipp (Finger höchstens 12 px gewandert, Liste nicht gescrollt, nicht länger als 1,5 s, kein Tipp, der eine
auslaufende Scrollbewegung anhält); `contextmenu` wird verhindert. Beim Blättern gilt `Z.stoebern` (2 Minuten) statt 60 bzw. 20 s bis zur Rückkehr.
Ducking: Wake Word und Mikro-Tipp melden `POST /ducking` an Saga (`Sprachkette`, nicht blockierend); Saga stellt Player im Raum
leiser bzw. pausiert sie und setzt sie zurück. Der Haken `Sprachkette.lokales_ducking(an)` ist für die spätere lokale Wiedergabe.

Raster des Ruhezustands (3027): Der Ruhezustand ist ein Raster aus 4 × 3 Feldern. Saga liefert die Lage in `/zustand`
als `"layout": {"version": 1, "spalten": 4, "zeilen": 3, "standard": …, "kacheln": [{"typ", "x", "y", "w", "h"}]}`
(x/y ab 0, w/h in Feldern; der Dienst reicht nur Form und Größen durch). Typen: `uhr` (Uhr und Datum), `termine`, `liste`
(alle freigegebenen Listen), `zuhause` (HA), `timer` und `zuletzt` („Zuletzt gesagt“). Unbekannte Typen (neuere Server)
werden übersprungen, leere Felder bleiben leer; ist die Lage kaputt (außerhalb, Überlappung, doppelter Typ), gilt der
Standard. Standard, auch bei älteren Servern ohne `layout`: links die Uhr (Zeile 1) über den Terminen (Zeilen 2–3),
rechts die Liste (Zeilen 1–2) über Zuhause (Zeile 3). Inhalte richten sich nach der Kachel (Container-Größen), nichts ragt
hinaus: Listen und Zuhause scrollen in sich (eine überlaufende Liste blendet unten sanft aus, solange noch etwas
folgt), Termine werden gekürzt („… weitere Termine“). Im Theme Saga entfällt der Runenkreis in kleinen Uhr-Kacheln. Schmale Fenster (bis 900 px)
zeigen eine Spalte in der Reihenfolge des Layouts (Zeile, dann Spalte). Leere Zuhause-Kachel (kein HA, nichts
freigegeben, älterer Server ohne `?kann=ha`): Sie wird ausgeblendet und ein Nachbar wächst hinein – zuerst die Kachel
direkt darüber mit gleicher Spaltenspanne (im Standard die Liste, dann über alle drei Zeilen), sonst die darunter, sonst
links/rechts mit gleicher Zeilenspanne; Listen und Termine gewinnen am meisten durch Höhe, ein Leer-Hinweis auf einem
Viertel des Bildschirms wäre nur Rauschen. Nur ohne solchen Nachbarn bleibt sie mit „Keine Geräte freigegeben“ stehen.
Timer: Mit Kachel `timer` stehen laufende Timer dort (sonst „Kein Timer läuft“); ohne sie (Standard) oben in der Liste,
ohne Liste bei der Uhr – laufende Timer verschwinden nie. „Zuletzt gesagt“ zeigt die letzte erkannte Frage und Antwort,
die das Display gezeigt hat, mit Uhrzeit, nur im Speicher der Seite (nichts auf Platte, kein eigener Weg zum Server);
nach 60 Minuten (und nach Neuladen) steht wieder „Noch nichts gesagt“.

Nach einem Update (3086): Ein Paket-Update startet nur `saga-raum` neu, der Kiosk-Browser verbindet sich wieder. Der
Dienst trägt seine Version in die ausgelieferte `index.html` ein (`meta saga-raum-version`) und schickt sie mit jedem
Zustand; weicht sie ab, lädt sich die Seite selbst neu, sobald niemand bedient (15 s ohne Berührung, keine Tastatur,
kein Dialog, kein Gespräch, keine Karte zum Nachlesen, kein offenes Rückgängig). Vorher prüft sie, dass der Dienst die neue
Seite wirklich ausliefert, und lädt je Zielversion höchstens einmal neu (`sessionStorage`). Alle Dateien der Oberfläche
kommen mit `Cache-Control: no-store`. Seiten aus der Zeit vor 3086 kennen das noch nicht: nach dem ersten Update auf
diese Version einmal den Kiosk neu starten (`systemctl restart saga-raum-kiosk`) oder das Gerät.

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
noch nicht bereit) nicht überschrieben wird. Es bleibt in der Startansicht und versucht erneut zu lesen, zuerst nach 30 s, dann
mit wachsendem Abstand bis 10 min (ein Logeintrag je Versuch). Ab dem dritten Versuch steht ein Hinweis in der Startansicht. Ist das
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
- `[pegel]`: Lautstärken, Mikro-Boost und Echo-Unterdrückung für den User-Dienst `saga-raum-pegel` (Abschnitt
  [Kiosk-Start und Pegel](#kiosk-start-und-pegel)). Ohne Einträge ändert er nichts.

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
ist nur offen, solange `saga-raum` verbunden, gekoppelt und nicht gesperrt ist und das Mikrofon am Display nicht
ausgeschaltet ist.

**Mikrofon aus (3193):** Den Mikrofon-Knopf in der Kopfzeile 3 s halten (ein Ring füllt sich) oder im Menü „Mikrofon
ausschalten“. `saga-raum` meldet dem Rechner dann `aktiv=false`; der Rechner schickt dem Helfer `mikro an=false`, `arecord`
endet. Es läuft keine Wake-Word-Auswertung, kein Pegel, nichts geht an Saga. Kurz tippen zeigt nur einen Hinweis,
`POST /api/zuhoeren` antwortet 409. Der Zustand steht in `<zustand>/einstellungen.json` (`mikro_aus`) und gilt beim nächsten
Start von `saga-raum` sofort. Timer klingeln weiter (der Rechner spricht auch inaktiv). Wieder ein: 3 s halten oder Menü.
Ist die Datei vorhanden, aber unlesbar (kaputtes JSON, kein Objekt, keine Rechte) oder `mikro_aus` kein Wahrheitswert, startet
das Mikrofon aus (3227, Datenschutz: es kann ausgeschaltet gewesen sein; Logeintrag), das nächste Schreiben merkt das dauerhaft.
Fehlt die Datei ganz (erster Start), ist es an. Scheitert das Schreiben, gilt der Schalter nur bis zum nächsten Neustart: Die
Antwort meldet `gemerkt:false`, der Zustand `anzeige.nicht_gemerkt`, und die Kopfzeile zeigt „Mikrofon aus – nicht dauerhaft
gespeichert“ (dazu ein Hinweis), bis ein Schreiben wieder gelingt.

**Datenschutz:** Audio und erkannter Text bleiben im Arbeitsspeicher; keine Dateien, kein Mitschnitt. Ins Journal
kommen nur Zustände, Fehlertypen und die Antwortzeit (`Sprachantwort 3.66 s nach Satzende (Stille …, Erkennung …,
Saga …, Ausgabe …)`), nie Text.

**Messung der Wake-Word-Auslösungen (3473):** Je Auslösung schreibt der Rechner eine Zeile mit Merkmalen, ohne Ton und ohne Text, z. B.
`Wake Word (0.92) anstieg=3 max1s=0.92 ueber03=4 verlauf=0.01,0.02,0.05,0.41,0.77,0.92 pegel_db=-31 grund_db=-48 vad_max=0.08
vad_mittel=0.03 vad_s=0.00 vad_ms=9`: Score-Verlauf vor dem Auslösen, Pegel der letzten Sekunde und Grundpegel in dBFS sowie Silero VAD
(aus faster-whisper) über die letzten 1,5 s, gerechnet nur beim Auslösen und nach dem Piep. Fehlt das Modell: `vad=-`. Danach das
Ergebnis: `nach Wake Word nichts gehoert` oder `Text nach Wake Word: woerter=N dauer=… segmente=… sprache_s=… no_speech=… logprob=…`
(Wortzahl und Kennzahlen von Whisper, nie der Text). Beim Rückfall über Saga loggt `saga-raum` die Wortzahl
(`Text nach Wake Word (Saga): woerter=N`). Antippen und Folgemodus zählen nicht. Am Ablauf ändert die Messung nichts.

**Lautstärke-Grenze beim Wake Word (3473, Standard aus):** Der Score des Wake Words misst die Ähnlichkeit, nicht die Lautstärke: Ein
deutliches „Hey Jarvis“ aus dem Nebenraum oder ein Flüstern löst mit hohem Score aus. Zwei Schlüssel in `[sprache]` schalten eine
Grenze ein:

- `min_pegel_db` (dBFS, −90 bis 0): Liegt `pegel_db` der Auslösung darunter, wird sie verworfen (`verworfen=leise`).
- `min_abstand_db` (dB, 0 bis 60): Liegt `pegel_db − grund_db` darunter, wird sie verworfen (`verworfen=abstand`). Gedacht für einen
  angehobenen Ruhepegel (laufender Fernseher, Dunstabzug): Dann ist der absolute Pegel hoch, obwohl niemand nah am Display spricht.

Verglichen werden genau die ganzzahligen Werte aus der Messzeile; gleich der Grenze gilt als laut genug. Eine verworfene Auslösung
erzeugt keinen Piep, keine Aufnahme und nichts an `saga-raum` (kein Ducking, kein „nicht verstanden“). Der Rechner lauscht sofort
weiter, das Wake-Word-Modell beginnt neu. Die Messzeile kommt trotzdem, mit `verworfen=leise` oder `verworfen=abstand` am Ende. Wer
Auslösungen zählt, filtert diese Zeilen heraus. Antippen und Folgemodus laufen nicht über das Wake Word und sind nicht betroffen.
Fehlt ein Schlüssel oder ist der Wert keine Zahl im Bereich, bleibt die Grenze aus (Logeintrag); ein gesetzter Wert steht beim Start
im Journal (`Wake Word nur ab min_pegel_db -33`). Die Werte hängen von Mikrofon und Aufnahmepegel ab und gehören deshalb ans einzelne
Gerät: erst einige Tage messen, dann die Grenze zwischen die `pegel_db` echter Ansprache und die der Fehlauslösungen legen.

**Rückfall:** Gibt Saga die Spracherkennung für dieses Display frei (`GET /api/raum/v1/hoeren`, geprüft alle 10 min),
schickt `saga-raum` die Aufnahme als WAV an `POST /api/raum/v1/hoeren` statt sie lokal zu erkennen. Scheitert das,
erkennt der Rechner lokal.

**Satzweise Ausgabe (3050):** Der Rechner teilt die Antwort in Sätze (`saetze.py`), synthetisiert den ersten sofort und schickt ihn
an den Helfer; die weiteren entstehen während der Wiedergabe (höchstens 1–2 Sätze Vorlauf). Es bleibt eine Wiedergabe (ein
`aplay`), „Ende der Wiedergabe“ ist das Ende des letzten Satzes. Ein Abbruch (`abbrechen`, neues `sagen`, Sperre, Sprachwechsel)
setzt eine Marke, danach geht nichts mehr an den Helfer; der Helfer nimmt `stopp` auch bei vollem Puffer an. Im Journal steht bei
„Sprachantwort“ die Zeit vom Satzende bis zum ersten Ton samt Synthese des ersten Satzes.

**Cloud-Stimme (3172):** Stellt der Besitzer in Saga für dieses Display ElevenLabs ein, meldet `/zustand?kann=…,stimme` das Feld
`stimme` (`anbieter`, `raten`). Dann bekommen **echte Antworten von Saga** den Zusatz `"stimme": "cloud"`. Eigene Sätze des
Displays (Fehler, „nicht verstanden“, Timer) spricht immer Piper, ohne Netz und ohne Wartezeit. Der Rechner hat kein Netz und holt
jeden Satz über `saga-raum`:

- Ereignis `{"ev": "stimme_hol", "id", "n", "text", "rate"}` auf dem Steuer-Socket.
- `saga-raum` ruft `POST /api/raum/v1/stimme`; das PCM (`audio/L16`) kommt als `S`-Rahmen zurück (8 Byte `id`/`n` + PCM),
  danach `{"cmd": "stimme_ende", "id", "n", "ok", "grund"}`.
- `{"ev": "stimme_stopp", "id"}` beendet laufende Abrufe (Verbindung zu, Saga bricht beim Anbieter ab).

Der Rechner entscheidet den **Rückfall auf Piper**, für diesen und alle weiteren Sätze der Antwort, nie zurück zur Cloud:

- kein Ton innerhalb von 1,5 s ab Anforderung oder ebenso langes Stocken (`zeit`),
- `stimme_ende` mit Fehler (sofort; Gründe von Saga wie `kontingent`, `zu_viele`, `schluessel`, `anbieter`, `aus`,
  `kein_schluessel`, `anfrage`, `zeit`, `stimme_unbekannt` (3172b: ElevenLabs kennt die Stimme nicht), dazu `alt` für einen Server ohne den Endpunkt, `offline`, `abbruch`),
- die Rate der lokalen Stimme steht nicht in `raten` (`rate`; dann gar keine Anfrage).

Bricht ein Satz mit Fehler ab, spricht Piper ihn ganz neu (lieber ein Stück doppelt als fehlende Wörter). Ein sauber beendeter,
aber kürzerer Strom ist nicht erkennbar und gilt als fertiger Satz. Das PCM wird immer auf ganze Samples gekürzt, auch über
Stückgrenzen. Es bleibt eine Wiedergabe in der Rate der lokalen Stimme; Abbruch, Selbsthören und Wecker wie oben. Nur Sprachen
mit lokaler Stimme bekommen die Cloud-Stimme (sonst gäbe es keinen Rückfall). Die Logzeile „Sprachantwort“ nennt die Quelle des
ersten Satzes: `(ElevenLabs)` bzw. `(lokal, Rueckfall: zeit)`; rein lokal ohne Zusatz. Fehlschläge stehen nur mit Grund im
Journal, nie mit Text.

**Folgemodus (3045):** Nach jeder KI-Antwort (Feld `ki` der Antwort; nicht Schnellweg, nicht Fehler) hört der Rechner nach dem Ende der
Sprachausgabe `folge_start_s` (5 s) ohne Wake Word weiter zu; die Oberfläche zeigt dazu einen ablaufenden Ring (Ereignis `zuhoeren`
mit `frist_s`, Ereignis `pegel` mit `stimme`). Ohne Sprache geht es still zurück zum Wake Word, nichts wird erkannt oder gesendet;
mit Sprache läuft die normale Kette, höchstens 5 Äußerungen hintereinander. Je Display abschaltbar (`/zustand`-Feld `folgemodus`,
Standard an, fehlt es: an; aus = nie ohne Wake Word). **Nicht verstanden (3047):** Nach dem Wake Word ohne erkannte Sprache sagt das
Display „Ich hab dich nicht verstanden“ in der Sprache des Displays (ohne Stimme dafür nur Anzeige), nicht im Folgemodus.

**Karte zum Nachlesen (3053):** Jede Sprachanfrage sagt `"kann": ["nachlesen"]`. Rezepte und Anleitungen kommen dann als Karte
(`art: "nachlesen"`), gesprochen wird nur ein kurzer Satz. Die Karte steht über dem Ruhezustand, bis jemand „Schließen“ tippt,
spätestens bis zum Beginn der Nachtzeit (`/zustand` „helligkeit“ `nacht_von`, sonst 22:00; nachts bis zum Morgen) und höchstens
16 Stunden; eine neue Karte ersetzt die alte. Sie liegt nur im Arbeitsspeicher (Neustart, Sperre, Entkoppeln: weg).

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

**Aktivierungswort (3188):** Das Display hört auf das Modell aus `[sprache] wachwort` (Standard `hey_jarvis`). Weitere
openWakeWord-Modelle im selben Ordner (`wach/<name>[_v<version>].onnx`, mit Prüfsumme) sind ebenfalls verfügbar; Kennung ist
der Dateiname ohne Endung und Version (`hey_jarvis`). Der Rechner meldet die verfügbaren Kennungen, `saga-raum` schickt sie
Saga mit `hallo` (`{"wachwoerter": [{"id": "hey_jarvis", "name": "Hey Jarvis"}], "wachwort": "hey_jarvis"}`, erneut, wenn
sich Liste oder aktives Modell ändern; ältere Server ignorieren das). Liefert Saga in `/zustand` ein `wake_word`, sucht der
Rechner das passende Modell („Hey Jarvis“ und `hey_jarvis` passen beide), lädt es im Hintergrund und wechselt; gibt es keins,
gilt das Standard-Modell, mit einer Warnung im Journal (`Aktivierungswort hey_saga ohne Modell - es gilt hey_jarvis`).
Leer oder ohne Feld (älterer Server): Standard-Modell. Eigene Aktivierungswörter brauchen ein trainiertes Modell.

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
journalctl -u saga-raum-rechner -b | grep -i stimme   # "stimme_th geladen", "Stimmen de, th"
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
Helfer, Modelle laden, nicht aktiv, am Display ausgeschaltet).

**Kopfzeile (3193):** Noten-Symbol = Player-Karte in „Zuhause“ ein/aus (gedrückt = sichtbar; Punkt = Musik läuft, während sie
ausgeblendet ist). Ausgeblendet bekommt ohne Home-Assistant-Kacheln die Liste den Platz von „Zuhause“. Gemerkt in
`einstellungen.json` (`player_aus`). Mikrofon: kurz tippen = zuhören, 3 s halten = aus/an (siehe „Mikrofon aus“).

## Wiedergabe auf dem Display (3128)

Das Display kann selbst Lautsprecher sein: Music Assistant → HA-Integration „saga“ (ein `media_player` je Display) → Saga →
`saga-raum` → Firefox (`<audio>`). Das Display (Gastnetz) spricht nur mit Saga; es braucht weder Firewall-Regeln noch Zugang zu
Music Assistant oder Home Assistant. Saga-Seite: `saga/raum_bruecke.py` (Server ab dem Stand mit Migration 52).

- **Befehle:** `saga_raum/wiedergabe.py` fragt `GET /api/raum/v1/medien/befehle?nach=&epoche=` (Long-Poll bis 25 s, Nummern
  fortlaufend, `nach` quittiert) und wendet `play_media`, `play`, `pause`, `stop`, `volume_set`, `volume_mute` der Reihe nach an.
  Fehler: Backoff (2-60 s offline, 30-600 s gesperrt); ein Server ohne die Endpunkte (404) pausiert die Schleife lange (1 h
  Obergrenze), alles andere läuft wie bisher. Gesperrt, entkoppelt oder getrennt beendet die Wiedergabe sofort.
- **Meldungen:** `POST /api/raum/v1/medien/meldung` bei Änderungen (höchstens eine je Sekunde) und alle 10 s, solange etwas spielt:
  state, position, duration, volume, muted, fehler, strom. Gemeldet wird immer die eigentliche Lautstärke (ohne lokales Ducking).
- **Strom:** Firefox bekommt nur `/strom/<zufall>` auf `127.0.0.1`; der Dienst holt den Strom mit seinem Token von
  `GET /api/raum/v1/medien/strom/<id>` und reicht ihn durch. Token und Strom-ID von Saga erreichen Firefox, die Oberfläche und das
  Log nie. Jedes neue `play_media`, `stop` und jedes Neuverbinden macht den alten lokalen Pfad sofort ungültig; es gibt nur eine
  Verbindung zur Zeit. Die Seite spielt per `<audio>` (`media-src 'self'`) und meldet `playing`, `pause`, `waiting`, `ended`,
  `error` und (gedrosselt) die Position über den lokalen WebSocket.
- **Ruhezeit:** Jede Antwort des Long-Polls bringt `deckel` (Saga: 22-7 Uhr 0,25). Ein steigender Deckel kappt die laufende
  Lautstärke sofort; `volume_set` und der Start liegen nie darüber.
- **Ducking:** `Sprachkette.lokales_ducking` senkt die Lautstärke des `<audio>`-Elements auf 30 % (Wake Word bis Ende der
  Antwort). Saga ducked den eigenen Lautsprecher nie über Home Assistant.
- **Abriss:** Bei Fehler oder Ende eines Dauerstroms (unbekannte Länge) verbindet der Dienst höchstens zweimal mit 1 s/3 s
  Wartezeit neu, solange Saga den Strom noch kennt (404: nein), sonst idle mit Fehler (`stream_abgerissen`, `strom_ungueltig`,
  `autoplay_blockiert`). Ein Strom mit bekannter Länge, der zu Ende ist, ist einfach zu Ende. Ohne Kontakt zu Saga länger
  als 60 s beendet das Display die Wiedergabe selbst (`kontakt_verloren`).
- Die Kachel „Jetzt läuft“ zeigt den eigenen Lautsprecher (und den Music-Assistant-Zwilling) wie jeden Player: Saga liefert ihn
  in `/zustand` (`medien`, Kennung `saga-eigen`), Titel und Cover kommen aus Home Assistant.

## Kiosk-Start und Pegel

### Kiosk (`saga-raum-kiosk.service`)

Die Unit startet auf tty1 eine echte Anmeldesitzung des Kiosk-Benutzers (Standard `raum`): `PAMName=login` legt über
`pam_systemd` eine logind-Sitzung an (Sitz `seat0`, VT 1, Typ `wayland`) und startet `user@<uid>.service` mit PipeWire,
`saga-raum-audio` und `saga-raum-pegel`. Darin wartet `saga-raum-kiosk` auf `127.0.0.1:<port>` (Port aus `raum.toml`,
alle 30 s ein Hinweis auf tty1) und ersetzt sich dann durch
`cage -d -- firefox --kiosk --private-window --no-remote --profile <Laufzeitordner>/saga-raum-firefox http://127.0.0.1:<port>/`.
Das Profil liegt unter `$XDG_RUNTIME_DIR` (tmpfs) und wird bei jedem Start neu angelegt; sein `user.js` erlaubt Autoplay
(`media.autoplay.default = 0`, `media.autoplay.blocking_policy = 0`) für die Wiedergabe auf dem Display - nur in diesem Profil, nicht
für andere Firefox-Nutzer - und schaltet Willkommensseite, Standardbrowser-Frage und Telemetrie ab.

- **tty1 gehört dem Kiosk.** Die Unit steht in `Conflicts=` mit `getty@tty1`, `autovt@tty1` und `kmsconvt@tty1`. Stehen
  beim Booten beide im Auftrag, verwirft systemd den Start des getty, egal ob `autovt@` auf `getty@` oder `kmsconvt@`
  zeigt und was in `getty.target.wants` steht. Den Autologin-Drop-in für `getty@tty1` braucht es nicht mehr.
- **Abstürze:** Neustart nach 2 s. Nach 5 Abbrüchen in 5 Minuten gibt die Unit auf, und auf tty1 erscheint ein
  normales `getty@tty1` (ohne Autologin) zum Reparieren.
- Das RPM schaltet die Unit **nicht** ein und ändert nichts in `/home`. Ein Update startet den Kiosk nicht neu (der neue
  Stand gilt ab dem nächsten Start).
- Anderer Kiosk-Benutzer: `systemctl edit saga-raum-kiosk.service` mit `[Service]` und `User=<name>`.
- Nicht zusammen mit einem Display-Manager (z. B. gdm) betreiben, der tty1 ebenfalls belegt.

Warum eine Unit und nicht Autologin plus `.bash_profile`: Der Autologin hängt daran, dass auf tty1 wirklich
`getty@tty1` läuft. Genau das ist auf Fedora 45 mit `kmscon` nicht sicher (`autovt@` zeigt auf `kmsconvt@`, Bugs-DB
3011). Die Unit belegt tty1 selbst, ist nach `saga-raum` geordnet, startet bei Abstürzen neu und braucht keine Dateien
im Home-Verzeichnis. Eine Anmeldung von `raum` auf einer anderen Konsole oder per SSH startet keinen zweiten Kiosk.

### Pegel (`saga-raum-pegel`, User-Dienst)

Beim Start der Sitzung setzt `saga-raum-pegel` die Werte aus `[pegel]` in `/etc/saga-raum/raum.toml`: Wiedergabe-
und Aufnahmelautstärke des Standardgeräts (`wpctl set-volume`, 0.0 bis 1.5), den Mikro-Boost (`amixer -c <karte> sset
<regler> <wert>`) und die Echo-Unterdrückung (`echo_cancel`, PipeWire `module-echo-cancel` über `pactl`; braucht
`pipewire-pulseaudio` und `pulseaudio-utils`, auf dem Gerät noch nicht erprobt). Was dort nicht steht, bleibt
unverändert; die mitgelieferte Vorlage setzt nichts. Ungültige Werte werden gemeldet und übersprungen.
`raum.toml` ist `%config(noreplace)`: Ein Update überschreibt eigene Werte nicht.

```
systemctl --user -M raum@ enable --now saga-raum-pegel.service
journalctl --user-unit saga-raum-pegel     # als raum bzw. root: journalctl _SYSTEMD_USER_UNIT=saga-raum-pegel.service
```

Den Namen des Boost-Reglers zeigt `amixer -c 0 scontrols` (Standard `Mic Boost`). Findet `saga-raum-pegel` den Regler
nicht, nennt es im Journal die Regler mit „Boost“ im Namen.

### Helligkeit (`saga-raum-licht`, User-Dienst)

Ist in Saga unter „Einstellungen › Verbindungen › Raumdisplays“ beim Display „Helligkeit automatisch anpassen“
eingeschaltet (Standard aus), regelt das Display seine Bildschirmhelligkeit selbst (Ticket 3054):

- **Lichtsensor:** `saga-raum` liest den iio-Sensor mit `name` `als` direkt aus sysfs (`in_illuminance_input`, sonst
  `(in_illuminance_raw + offset) * scale`, nur lesen, kein `iio-sensor-proxy`) alle 2 s. Es zählt der Median der
  letzten 30 s, dazu eine Hysterese von 8 Prozentpunkten: Eine vorbeilaufende Person oder ein kurzer Schatten ändern
  nichts. 1 lx und weniger ergibt die Mindest-, 400 lx und mehr die Höchsthelligkeit (logarithmisch dazwischen).
- **Ohne Sensor nach der Uhrzeit:** tagsüber Höchsthelligkeit, in den 3 Stunden vor der Nachtzeit abfallend, in der
  Stunde danach wieder ansteigend. Ein Sensor gilt erst als brauchbar, wenn er in den letzten 36 Stunden einmal Licht
  gemessen hat; einer, der dauernd 0 liefert, dunkelt das Display also nicht tagsüber ab.
- **Nachtzeit** (Standard 22:00 bis 06:30, Zeitzone des Displays aus Saga): Mindesthelligkeit (Standard 10 %).
- **Kurz heller bei Aktivierung** (das Display hört zu, denkt oder antwortet; ein Hinweis wie „Timer abgelaufen“) und bei
  Berührung: 30 s lang mindestens 60 % zwischen Mindest- und Höchsthelligkeit.
- **Übergänge** blendet `saga-raum-licht` weich ein (Prozent „wie gesehen“, quadratisch auf den Rohwert umgerechnet);
  mit „Bewegung reduzieren“ langsamer und ohne schnelles Aufhellen.

Schreiben darf `saga-raum` nicht (`ProtectKernelTunables`, kein root). Das übernimmt der User-Dienst `saga-raum-licht`
des Kiosk-Benutzers: Er holt den Zielwert von `GET http://127.0.0.1:<port>/api/helligkeit` und setzt ihn über logind
(`org.freedesktop.login1.Session.SetBrightness`), was der Besitzer einer Sitzung auf `seat0` ohne root darf. Es gibt
also keine udev-Regel und keine neue Gruppe. Ist die Automatik aus, kehrt er einmal zur Ausgangshelligkeit zurück (der
Helligkeit vor seinem ersten eigenen Schreiben, mindestens gut lesbar), ebenso beim Beenden – auch mitten in einer Blende.
Diesen Wert merkt er sich in `~/.local/state/saga-raum/helligkeit-ausgang` des Kiosk-Benutzers (`StateDirectory=` der
Unit; sonst wäre in der Sandbox nichts beschreibbar) und entfernt die Datei erst, wenn die Rückkehr geschrieben ist. So
stellt auch ein Neustart oder Absturz im gedimmten Zustand die Helligkeit wieder her. Startet der Dienst vor der
Kiosk-Sitzung (Linger) oder scheitert das Setzen aus einem anderen Grund, versucht er es alle 5 s erneut. Ist
`saga-raum` 2 Minuten am Stück nicht erreichbar (gestoppt, ältere Version ohne `/api/helligkeit`), kehrt er ebenfalls
einmal zur Ausgangshelligkeit zurück, damit das Display nicht nachts gedimmt bis in den Tag bleibt; ein kurzer Neustart
von `saga-raum` ändert nichts. Den Port liest er nach jedem Fehler neu aus `raum.toml`.

```
systemctl --user -M raum@ enable --now saga-raum-licht.service
journalctl _SYSTEMD_USER_UNIT=saga-raum-licht.service          # als root
```

### Umstieg von der Handfassung

Bisher: Autologin über `/etc/systemd/system/getty@tty1.service.d/autologin.conf`, Kiosk-Start in
`/home/raum/.bash_profile`, Pegel von Hand. Als root auf dem Gerät, am besten per SSH:

```
dnf install ./saga-raum-<v>.noarch.rpm                       # aus raum/dist oder dem CI-Artefakt, nicht auf dem Gerät gebaut
mkdir -p /root/raum-handfassung
cp -a /home/raum/.bash_profile /root/raum-handfassung/bash_profile
mv /etc/systemd/system/getty@tty1.service.d/autologin.conf /root/raum-handfassung/
# in /home/raum/.bash_profile die Zeilen mit dem Warten auf 127.0.0.1:8790 und "cage ... firefox" entfernen
systemctl daemon-reload
systemctl enable saga-raum-kiosk.service
systemctl --user -M raum@ enable saga-raum-pegel.service     # nach dem Eintragen von [pegel] in /etc/saga-raum/raum.toml
systemctl --user -M raum@ enable saga-raum-licht.service     # Helligkeit (wirkt erst, wenn sie in Saga eingeschaltet ist)
systemctl reboot
```

`getty@tty1` darf eingeschaltet bleiben (die Unit gewinnt beim Booten), ebenso der Ausschalter für
`kmsconvt@tty1`. Prüfen nach dem Neustart: `systemctl status saga-raum-kiosk`, `loginctl` (Sitzung von `raum` auf
`seat0`/`tty1`), `systemctl --user -M raum@ status saga-raum-audio saga-raum-pegel saga-raum-licht`. Die Meldungen von Kiosk, cage
und Firefox stehen unter `journalctl -b -t saga-raum-kiosk` (die Prozesse laufen in der Sitzung, `-u` zeigt nur Start
und Ende der Unit).

Zurück zur Handfassung:

```
systemctl disable --now saga-raum-kiosk.service
cp -a /root/raum-handfassung/bash_profile /home/raum/.bash_profile
mv /root/raum-handfassung/autologin.conf /etc/systemd/system/getty@tty1.service.d/
systemctl daemon-reload
systemctl disable kmsconvt@tty1.service; systemctl enable getty@tty1.service
systemctl restart getty@tty1.service                         # oder systemctl reboot
```

## Bauen

**Nie auf dem Raumdisplay bauen.** `rpm-build` zieht dort Dutzende Pakete nach, darunter `yama-ptrace-enable`, das
`kernel.yama.ptrace_scope` auf 0 setzt. Die Bau-Skripte laufen deshalb auf einem Bau-Rechner mit `podman` (oder
`docker`) und bauen in einem Wegwerf-Container (`registry.fedoraproject.org/fedora:45`, `--rm`). Die Quellen sind dort
nur lesbar eingehängt, auf dem Bau-Rechner landet nur das fertige RPM in `raum/dist/`:

```
sh raum/build-rpm.sh           # -> raum/dist/saga-raum-<v>-<r>.noarch.rpm
sh raum/build-rechner-rpm.sh   # -> raum/dist/saga-raum-rechner-<v>-<r>.x86_64.rpm (laedt die Wheels aus rechner-requirements.txt, SHA-256)
```

`RAUM_BAU_IMAGE` wählt ein anderes Abbild, `RAUM_BAU_CONTAINER=docker` erzwingt docker. Läuft ein Skript schon in einem
Container (CI-Job mit `container:`), baut es direkt dort. Außerhalb eines Containers ohne podman/docker bricht es ab.
Die RPMs aus `main` baut auch der Workflow „Raumdisplay (RPM)“ (`.github/workflows/raum-rpm.yml`) und legt sie als
Artefakt `raum-rpm` ab, ohne Signatur und ohne Release. Aufs Gerät kommt nur das fertige RPM (`dnf install ./….rpm`).

Das RPM bringt die systemd-Unit (eigener Benutzer `saga-raum`, `ProtectSystem=strict`, `NoNewPrivileges`, einzige
Schreibstelle `/var/lib/saga-raum`) und hängt von `python3-aiohttp`, `python3-cryptography` und `python3-qrcode` ab.
Danach: `systemctl enable --now saga-raum`. Kiosk und Pegel: Abschnitt [Kiosk-Start und Pegel](#kiosk-start-und-pegel).

`saga-raum-rechner` bringt die Bibliotheken (numpy, onnxruntime, ctranslate2, faster-whisper, tokenizers, piper-tts)
unter `/usr/lib64/saga-raum-rechner/`, die Units und den Benutzer. Nicht dabei: `av`, `huggingface_hub` und das Paket
`openwakeword` (der Rechner nutzt nur dessen Modelle).

Die Vergleichssymbole (`saga_raum/ui/siegel/`, Farbe Smaragd) stammen aus dem Saga-Server (`static/siegel/`,
eigens für Saga gestaltet, AGPL-3.0 wie Saga und diese Apps).

## Tests

```
cd raum
python3 -m pytest tests/                          # gegen die Server-Attrappe tests/attrappe.py (Sprache: numpy)
RAUM_MODELLE=/var/lib/saga-raum-modelle RAUM_WAKE_WAV=<16-kHz-wav> python3 -m pytest tests/test_sprache.py -k openwakeword
sh tests/browser/lauf.sh                           # Playwright (Tastatur, Ansichten); SHOTS=<ordner> für Screenshots
SKRIPT=karussell.js sh tests/browser/lauf.sh      # Player-Karussell (3191), mit gefälschter Uhr (page.clock)
RAUM_BRUECKE=1 SKRIPT=wiedergabe.js sh tests/browser/lauf.sh    # <audio> in einem echten Browser (3128); ohne Audiogerät: SKIP
```

`tests/probelauf_kette.py` ist die Probe der ganzen Kette (echter Saga-Server, dieser Dienst, MP3-Attrappe); Aufruf im Kopf der Datei.

Die Tests brauchen `aiohttp`, `cryptography` und `qrcode` (bzw. `segno`), die Browser-Tests zusätzlich Node mit
`playwright-core` und Chromium. Sie benutzen nur 127.0.0.1 und die Ports 9021–9028 (`RAUM_TEST_PORT` verschiebt die drei
Ports der pytest-Reihen, `RAUM_ATT_PORT`/`RAUM_UI_PORT`/`RAUM_CTL_PORT` die der Browser-Tests).
