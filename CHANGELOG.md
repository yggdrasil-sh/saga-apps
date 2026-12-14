# Changelog

Alle nennenswerten Änderungen an den Saga-Apps. Format nach [Keep a Changelog](https://keepachangelog.com/de/1.1.0/),
Versionen nach [Semantic Versioning](https://semver.org/lang/de/). Neue Version: `tools/set-version.sh x.y.z`,
Abschnitt hier ergänzen, auf `main` bringen – GitHub baut und veröffentlicht dann alle Downloads.

## [Unveröffentlicht]

### Neu

- **Android: QR-Kopplung wartet auf die Bestätigung im Browser (3660):** Nach dem Scannen und „Koppeln“ zeigt die App „Bitte im Browser
  bestätigen“ mit dem Gerätenamen und einem Abbrechen-Knopf und fragt alle paar Sekunden beim Server nach, bis dort „Zulassen“ gedrückt
  wurde (Frist laut Server, sonst 90 Sekunden). Abgelehnt, abgelaufen oder von zwei Geräten gescannt: die App zeigt den Text des Servers.
  Im Hintergrund pausiert das Nachfragen und läuft bei der Rückkehr weiter, solange die Frist läuft; Abbrechen beendet es. Ältere Server, die sofort antworten, funktionieren unverändert.
  Das Gerät bekommt erst nach dem Zulassen ein Token; ein abfotografierter QR-Code allein reicht nicht mehr.

- **Raumdisplay: Lautstärke-Grenze beim Wake Word (3473):** Neue Schlüssel `min_pegel_db` und `min_abstand_db` in `[sprache]` von
  `raum.toml`, beide standardmäßig aus. Ist die Auslösung leiser als die Grenze (oder nicht weit genug über dem Ruhepegel), verwirft der
  Rechner sie: kein Piep, keine Aufnahme, kein „nicht verstanden“, er lauscht weiter. Gegen Rufe aus anderen Räumen, die das Wake Word
  mit hohem Score auslösen. Die Messzeile im Journal bleibt und trägt dann `verworfen=leise` bzw. `verworfen=abstand`. Antippen und
  Folgemodus sind nicht betroffen.

- **Raumdisplay: Messung der Wake-Word-Auslösungen im Journal (3473):** Je Auslösung eine Zeile mit Merkmalen (Score-Verlauf der letzten
  Sekunde, Pegel und Grundpegel, Silero VAD im Schatten über die letzten 1,5 s) und danach das Ergebnis („nichts gehört“ bzw. Wortzahl mit
  Kennzahlen von Whisper). Nie Ton, nie Text. Grundlage, um Fehlauslösungen (Fernseher, Geräusche) später gezielt zu verhindern; am Verhalten
  ändert sich nichts.

- **Linux: Widget „Lesen“ (BookOrbit-Leseliste) wird angezeigt (3364):** Statt „Widget – a newer app version is needed“ zeigt die App das
  Widget mit Cover, Titel, Autor und Fortschritt (Varianten Gerade am Lesen, Leseziel, Lesesträhne; leer und ohne Verbindung mit Hinweis).
  Voraussetzung ist die Server-Fähigkeit `bookorbit1`; ältere Server zeigen weiter den Hinweis. Die Daten sind immer die der betrachtenden
  Person, die Cover kommen über den Saga-Server und liegen nur im Speicher (nie im gemeinsamen Bilder-Zwischenspeicher auf der Platte,
  beim Abmelden/Kontowechsel vergessen). Reihe `linux/tests/test_lesen_widget.py`.

- **Raumdisplay: „+N weitere“ in der Kachel „Zuhause“ ist antippbar:** Was in der Kachel nicht mehr in ganzen Reihen Platz hat, stand bisher
  nur als Zahl im Kopf. Die Zahl ist jetzt ein Knopf (mind. 48 px hoch): Tippen zeigt alle Geräte in einer Ansicht über dem Ruhezustand,
  mit denselben Kacheln und derselben Bedienung wie in der Kachel (Knöpfe lösen genau einmal aus, Werte stehen als Anzeige da). Zurück
  per „Schließen“ (großer Knopf), Tipp neben die Karte oder Escape; ohne Berührung nach 60 s geht die Ansicht von selbst zu, ebenso beim
  Sprechen, bei einer Karte zum Nachlesen oder wenn das Display den Ruhezustand verlässt. Browser-Reihe `raum/tests/browser/ha_weitere.js`.

- **Raumdisplay: Bibliothek in der Player-Vollansicht (3192):** In der Vollansicht steht links wie bisher „Jetzt läuft“, rechts die
  Bibliothek des eigenen Lautsprechers (Music Assistant über Saga und Home Assistant) mit den Reitern Playlists · Alben · Künstler ·
  Titel · Als Nächstes und einer Suche mit der Bildschirmtastatur. Künstler → Alben → Titel mit „Zurück“ (der Scrollstand bleibt).
  Tippen auf eine Playlist oder ein Album spielt sofort, ein Knopf auf der Kachel zeigt die Titel; ein Titel hat „Als Nächstes“ und
  „Jetzt“. Lange Listen (122 Alben, 500 Titel) zeichnen nur die sichtbaren Zeilen, Cover werden erst bei Bedarf geholt (Saga holt sie
  vom Music-Assistant-Rechner, das Display kennt nur Kennungen). Echter Touch: Scrollen spielt nie (nur ein sauberer Tipp zählt:
  Finger nicht gewandert, Liste nicht gescrollt, keine auslaufende Scrollbewegung angehalten), kein Menü nach 0,5 s (`contextmenu`),
  kein Pointer-Capture. Beim Blättern verlängert sich die Rückkehrzeit des Vollbilds auf 2 Minuten; der Einbrennschutz beim
  Festhalten gilt unverändert. Ohne Bibliothek (älterer Server, Player ohne Music Assistant) bleibt das Vollbild wie bisher, ohne
  Meldung. Saga ab dem Stand mit `bibliothek` in `/zustand`; Browser-Reihe `raum/tests/browser/bibliothek.js`.

- **Raumdisplay: Kopfzeile mit Noten-Schalter und Mikrofon aus (3193):** Neben Konto, Mikrofon und Zahnrad steht ein Noten-Symbol:
  Tippen blendet die Player-Karte in „Zuhause“ aus bzw. wieder ein (gedrückt = sichtbar, in der Akzentfarbe des Themes hinterlegt,
  `aria-pressed`). Ausgeblendet zählen die Player für das Raster nicht: ohne Home-Assistant-Kacheln verschwindet „Zuhause“ und die
  Einkaufsliste wächst über die frei werdenden Felder; mit HA bleibt „Zuhause“, nur ohne Player, und wächst nicht mehr für Musik.
  Der Player erscheint nicht von selbst, wenn Musik startet; ein kleiner Punkt am Noten-Symbol zeigt dann „es läuft was“.
  „Zeig den Player“ per Sprache öffnet das Vollbild weiterhin. Findet eine leere Kachel „Zuhause“ keinen einzelnen Nachbarn mit
  gleicher Spanne, wachsen jetzt mehrere Nachbarn, die zusammen genau ihre Spanne abdecken (z. B. Termine und Liste über einer
  breiten Zuhause-Kachel). Der Mikrofon-Knopf hat zwei Funktionen: kurz tippen = zuhören, 3 s halten = Mikrofon aus (ein Ring füllt
  sich, bei „Bewegung reduzieren“ in Stufen; vorher loslassen tut nichts). Halten geht auch mit echtem Touch: der Knopf
  wertet Touch-Ereignisse aus, ein frühes `pointercancel` des Browsers bricht das Halten nicht ab, kein Kontextmenü. Aus heißt aus: `saga-raum` schickt dem Sprach-Rechner
  `aktiv=false`, der Audio-Helfer beendet `arecord`, es gibt weder Wake Word noch Pegel noch Audio an Saga; das Symbol ist rot mit
  Strich, daneben „Mikrofon aus“, ein Tipp zeigt nur einen Hinweis. Wieder ein: 3 s halten oder im Menü (Zahnrad) „Mikrofon
  einschalten“ (auch für Tastatur und Vorleser). Beide Schalter merkt sich der Dienst in `einstellungen.json` (`mikro_aus`,
  `player_aus`); sie gelten nach einem Neustart sofort, das Mikrofon öffnet sich dabei nie kurz. Timer klingeln auch bei
  ausgeschaltetem Mikrofon. Kein Server-Teil nötig.
- **Raumdisplay: Player als Wisch-Karussell (3191):** Die Kachel „Zuhause“ zeigt die freigegebenen Player nicht mehr untereinander,
  sondern als EINE Karte, durch die man nach links/rechts wischt; darunter Pfeile ‹ › (mit Namen für Vorleser) und Punkte, mit
  einem Player keins davon. Reihenfolge stabil (eigener Lautsprecher zuerst, dann wie Saga liefert, nie nach Zustand). Vorne steht
  der eigene Lautsprecher, wenn er spielt oder keiner spielt (dann mit letztem Titel/Cover, soweit Saga ihn meldet; Play setzt fort),
  sonst der Player, der spielt; spielt ein anderer mit, steht „… läuft auch“ neben den Punkten. Nach eigenem Wischen/Tippen bleibt
  die Wahl 30 s nach der letzten Berührung, ein offenes Vollbild hält den Player fest. Vollbild und „Zeig den Player“ zeigen immer
  den sichtbaren Player; jede erreichbare Karte öffnet per Tipp das Vollbild (vorher öffneten die kleinen Karten nichts). Gleiten
  dezent, ohne bei „Bewegung reduzieren“. Braucht für den Vorrang das Feld `eigen` (Saga 3191); ältere Server: ohne eigenen Vorrang.
- **Raumdisplay: ElevenLabs als wählbare Stimme, Display-Teil (3172):** Das Display meldet `kann=…,stimme` und übernimmt
  `stimme` aus `/zustand` (anbieter `elevenlabs`/`lokal`, erlaubte Raten; ältere Server: lokal). Echte Antworten von Saga
  spricht es dann satzweise mit der Cloud-Stimme: Der Sprach-Rechner (ohne Netz) fordert jeden Satz über `saga-raum` an, das
  `POST /api/raum/v1/stimme` ruft und das PCM als neuen `S`-Rahmen weiterreicht. Die lokale Stimme (Piper) bleibt Standard und
  Rückfall: Kommt der erste Ton nicht binnen 1,5 s, meldet Saga einen Fehler oder ein leeres Kontingent, oder passt die Rate
  nicht, spricht Piper diesen und alle weiteren Sätze der Antwort; nie zurück zur Cloud, das Display bleibt nie stumm. Abbruch
  (Wake Word, Antippen, Schließen) beendet auch laufende Abrufe. Eigene Sätze des Displays (Fehler, „nicht verstanden“, Timer)
  bleiben lokal. Es bleibt eine Wiedergabe mit einer Rate. Die Logzeile „Sprachantwort“ nennt die Quelle des ersten Satzes
  (`ElevenLabs` bzw. `lokal, Rueckfall: <grund>`).

- **Raumdisplay: vollwertiger Player (3128):** Die große Karte „Jetzt läuft“ hat Spulbalken (dünn gezeichnet, Trefferhöhe ≥ 64 px,
  Tippen springt, Ziehen spult, die Zeit steht beim Ziehen groß da), Zurück/Play/Weiter (72–96 px), einen Lautstärke-Regler mit Marke
  „nachts max. 25 %“ und nur die Knöpfe, die Saga unter `kann` meldet. Ein Tipp auf Cover oder Titel öffnet den Vollbild-Player: großes
  Cover, Zufall · Zurück · Play/Pause · Weiter · Wiederholen (Aus/Alle/Titel), Lautstärke und „Als Nächstes“ (nur lesen). Schließen per
  Knopf oder Wischen nach unten, Auto-Zurück nach 60 s (spielt) bzw. 20 s (nichts läuft) ohne Berührung, nicht beim Scrollen oder
  Ziehen; Wake Word, Timer-Ansage, Rezept und Menüs liegen darüber, danach ist das Vollbild wieder da. „Vollbild lassen“, „Player
  anlassen“, „Cover anzeigen“ oder langes Drücken auf die Stecknadel halten es fest (bis „Player schließen“, Wegwischen, Musikende oder 10 Minuten Pause);
  festgehalten verschiebt sich das Layout alle 60 s um 2–4 px (höchstens ±8 px, 1 s, bei „ruhig“ ohne Animation) und dunkelt nach
  10 min ohne Berührung auf 50 % ab. Neu im Dienst: `POST /api/medien_befehl` mit `wert` für spulen, zufall, wiederholen, lautstaerke.

- **Raumdisplay als eigener Lautsprecher, Display-Teil (3128):** Der Dienst spielt, was Music Assistant über die Home-Assistant-Integration
  „saga“ und Saga schickt (Befehle per Long-Poll, Zustandsmeldung, Strom über Saga): `<audio>` in der Kiosk-Oberfläche, der Strom
  kommt über einen zufälligen, kurzlebigen lokalen Pfad - Token und Strom-ID von Saga erreichen Firefox nie. Autoplay nur im eigenen
  Kiosk-Profil (`saga-raum-kiosk` legt es bei jedem Start unter `$XDG_RUNTIME_DIR` an). Lokales Ducking über
  `Sprachkette.lokales_ducking`, Lautstärke-Deckel der Ruhezeit von Saga, Neuverbinden nach einem Abriss (höchstens zweimal),
  Schluss bei gesperrt, entkoppelt und ohne Kontakt zu Saga. Ein Server ohne die Endpunkte stört nichts.
- **Raumdisplay: „Jetzt läuft“ und Musik leiser beim Zuhören (3051):** Das Display meldet `kann=ha,medien`; Saga liefert dann
  `medien` (die für dieses Display freigegebenen Mediaplayer) und lässt die Medien-Knöpfe und Player-Anzeigen in „Zuhause“
  weg. Jeder aktive Player erscheint als Karte mit Titel, Künstler bzw. Serie/Staffel/Folge, App, Cover (über Saga, nie
  direkt von Home Assistant), Fortschrittsbalken (läuft am Display weiter) und genau den Knöpfen, die der Player laut Home
  Assistant kann (Abspielen/Pause, Vor, Zurück, Lauter, Leiser); aus/bereit ruhig, nicht verfügbar ausgegraut. Spielt ein Player,
  nimmt „Zuhause“ im Standard-Raster der Liste ein Feld ab; in einer zu kleinen Kachel bleibt Titel + Abspielen/Pause.
  `POST /api/medien_befehl` (nur ids aus dem letzten `/zustand`, nur gemeldete Funktionen), `GET /api/medien/<id>/cover` (ohne
  Origin-Kopf, nur Kennungen des letzten `/zustand`). `/zustand` alle 10 s, solange ein Player spielt oder pausiert. **Ducking:** Wake
  Word und Antippen des Mikros melden `POST /ducking` an Saga (nicht blockierend, Erneuerung alle 15 s, Ende verzögert gegen
  Hin-und-her im Folgemodus, 3 s Frist); Haken `Sprachkette.lokales_ducking` für die lokale Wiedergabe (noch ohne Wiedergabe).
- **Raumdisplay: Ruhezustand als Raster mit Layout aus Saga (3027), Kachel „Zuhause“ (3089):** Der Ruhezustand ist ein
  Raster aus 4 × 3 Feldern; die Lage der Kacheln (Uhr, Termine, Liste, Zuhause, Timer, „Zuletzt gesagt“) kommt von Saga
  (`layout` in `/zustand`), ältere Server ohne Layout zeigen den Standard: links Uhr über Terminen, rechts Liste über
  Zuhause. Unbekannte Kacheltypen werden übersprungen, kaputte Lage fällt auf den Standard zurück. Inhalte passen sich der
  Kachel an, nichts ragt hinaus (Listen und Zuhause scrollen in sich, Termine enden mit „… weitere Termine“). „Zuhause“
  steht jetzt rechts unten statt halbbreit unter den Terminen, mit sichtbarer Überschrift und einer Schrift für Name,
  Zustand und Wert; ohne Geräte wächst die Liste in die Fläche. Laufende Timer stehen in der Timer-Kachel, ohne sie oben in
  der Liste. „Zuletzt gesagt“ zeigt die letzte Frage und Antwort eine Stunde lang, nur im Speicher der Seite. Auch mit
  wenig Inhalt füllt jede Kachel ihre Rasterfläche (die letzte Listen-Karte streckt sich bis zur Unterkante, kein leerer
  Hintergrund mehr darunter); Textwerte wie „Nicht verfügbar“ stehen in Namensgröße und ganz lesbar (notfalls zweizeilig),
  Zahlen bleiben groß; passen alle Geräte, werden die Zuhause-Kacheln höher (bis etwa doppelte Mindesthöhe).
- **Raumdisplay: Kachel-Leiste „Zuhause“ nach Entwurf, Seite lädt nach Updates neu (3086):** Die Home-Assistant-Kacheln
  stehen jetzt als Leiste unter beiden Spalten (vier je Reihe, mind. 72 px, höchstens zwei Reihen sichtbar, darüber scrollt
  die Leiste); die Karte oben rechts entfällt, die Listen bekommen den Platz zurück. Aktionen zeigen ein Symbol je Domain
  und – mit `art`/`zustand` von neueren Servern – „An“/„Aus“ bzw. „Spielt“/„Pausiert“, „an“ im Akzent des Themes; beim Tipp
  „schaltet …“, danach der erwartete Zustand, bis HA ihn bestätigt (höchstens 10 s), der Dienst fragt dafür 3 s nach dem
  Tipp noch einmal ab. Anzeigen sind keine Knöpfe mehr; `media_player` zeigt ehrlich „Nichts läuft“ oder „Nicht verfügbar“
  statt „Bereit“. Ältere Server funktionieren wie bisher. Außerdem lädt sich die Oberfläche nach einem Update des Dienstes
  selbst neu (Version in `index.html` und im Zustand), sobald niemand bedient, höchstens einmal je Version – bisher lief
  Firefox im Kiosk nach einem Update mit der alten Seite weiter.
- **Raumdisplay: Home-Assistant-Kacheln im Ruhezustand (3082):** saga-raum fragt `/zustand?kann=ha` ab; Saga (ab 2962)
  liefert dann die freigegebenen Aktionen und Anzeigen dieses Displays, ältere Server ignorieren den Parameter (dann wie
  bisher). Im Ruhezustand steht oben rechts die Karte „Zuhause“: Anzeigen als Kachel mit Name und Wert (Zahlen deutsch
  formatiert, häufige HA-Zustände wie `playing` übersetzt, nicht erreichbar als „–“, aktualisiert mit dem Zustand-Takt),
  Aktionen als Knopf mit Name und Wirkung (kompakt, drei Spalten; die Karte ist höchstens 50vh hoch und scrollt darüber in
  sich, damit die erste Liste sichtbar bleibt). Ein Tipp geht über den lokalen Dienst (Ursprungsprüfung wie bei allen
  schreibenden Aufrufen), der nur ids aus dem letzten `/zustand` an `POST /api/raum/v1/ha/aktion` schickt und dieselbe
  Aktion danach 1 s sperrt; der Knopf bleibt während der Anfrage und solange ✓ steht (2,5 s) gesperrt, damit ein
  Doppeltipp ein „Umschalten“ nicht gleich wieder zurücknimmt. Fehler zeigen den ehrlichen Satz von Saga (502
  `raum_ha_fehler` gilt dafür nicht mehr als „Saga ist nicht erreichbar“). Ist die Gegen-Aktion freigegeben, bietet der
  Hinweis „Rückgängig“ an (wie bei Listen). Wie Saga höchstens 20 Aktionen und 12 Anzeigen, lange Namen gekürzt, keine
  Animation, Farben aus dem Theme; ohne Einträge keine Karte. Bisher meldete das Display `kann=ha`
  nicht an, Saga schickte beide Listen leer und es erschien nichts.
- **Raumdisplay: Karte zum Nachlesen für Rezepte und Anleitungen (3053):** saga-raum schickt bei jeder Sprachanfrage
  `"kann": ["nachlesen"]`. Bringt die Antwort eine Karte `art: "nachlesen"` (Saga ab 3053), zeigt das Display sie als eigene
  Ansicht über dem Ruhezustand (auch offline): großer Titel, Hinweis, Zutaten und nummerierte Schritte getrennt, per Touch
  scrollbar (Kopf mit großem „Schließen“ bleibt stehen), laufende Timer im Kopf. Die Karte bleibt, bis jemand „Schließen“
  tippt, spätestens bis zum Beginn der Nacht (`nacht_von` aus `/zustand` „helligkeit“, sonst 22:00; kommt sie nachts, bis
  zum Morgen, 06:30) und höchstens 16 Stunden. Eine neue Karte ersetzt die alte; Aktivierung, neue Fragen und kurze
  Antworten liegen darüber, danach ist die Karte wieder da. Kommt die Antwort mit Karte, zeigt das Display gleich die Karte
  (kein Schleier). Gesperrt, entkoppelt oder Sprache aus: Karte weg; nur im Arbeitsspeicher. Beschriftungen kommen übersetzt
  vom Server (deutscher Rückfall), Themes (Hell, Dunkel, Saga, Sayuri, Pergament) mit eigenen Schriften, keine Animation.
  Ältere Server ignorieren `kann` und liefern keine Karte: alles wie bisher.

- **Raumdisplay: Helligkeit automatisch (3054):** Ist „Helligkeit automatisch anpassen“ für das Display in Saga an
  (`helligkeit` aus `/zustand`, Saga ab 3054; fehlt das Feld, bleibt alles wie bisher), rechnet `saga-raum` die Helligkeit aus:
  Lichtsensor (iio `als`, direkt aus sysfs, nur lesen; Median über 30 s und 8 Prozentpunkte Hysterese, eine vorbeilaufende
  Person ändert nichts), ohne brauchbaren Sensor nach der Uhrzeit (abends abfallend); in der Nachtzeit Mindesthelligkeit, bei
  Aktivierung (Sprachkette nicht in Ruhe, neuer Hinweis wie ein abgelaufener Timer) und Berührung 30 s heller. Neuer
  User-Dienst `saga-raum-licht` (Kiosk-Benutzer, `systemctl --user -M raum@ enable --now saga-raum-licht.service`) holt den
  Wert lokal (`GET /api/helligkeit`, lange Anfrage) und blendet ihn weich über logind ein (`Session.SetBrightness`) – keine
  udev-Regel, keine neue Gruppe, `saga-raum` bleibt ohne Schreibrechte auf `/sys`. Mit „Bewegung reduzieren“ langsamere
  Übergänge. Die Ausgangshelligkeit merkt sich der Dienst dauerhaft (`~/.local/state/saga-raum/helligkeit-ausgang` über
  `StateDirectory=` der Unit, nie ein selbst geschriebener Wert, ohne Symlinks); Automatik aus und Ende des Dienstes stellen
  sie wieder her (mindestens gut lesbar, ohne Datei mindestens 50 %), auch nach Neustart oder Absturz im gedimmten Zustand
  und bei einem Ende mitten in der Rückkehr (die Datei verschwindet erst, wenn der Wert geschrieben ist). Scheitert das
  Setzen (z. B. Dienst vor der Kiosk-Sitzung gestartet), versucht er es alle 5 s erneut. Ist `saga-raum` 2 Minuten am
  Stück nicht erreichbar (gestoppt, ältere Version ohne `/api/helligkeit`), geht es einmal zur Ausgangshelligkeit zurück;
  ein geänderter Port in `raum.toml` wirkt ohne Neustart. Beim Beenden bricht `saga-raum` offene lange Anfragen sofort ab
  (Update ohne 25 s Wartezeit, kein Zurückblenden beim normalen Neustart).

- **Raumdisplay: Themes ohne Dauerlast (3039):** Im Ruhezustand läuft keine Endlos-Animation mehr (Saga-Schimmer der Uhr,
  Sayuri-Leuchten, Funkeln, Nebel, Blütenblätter): Die Oberfläche startet jeden Effekt nur alle paar Sekunden für einen
  einmaligen Durchlauf, dazwischen wird nichts neu gezeichnet. Aussehen und Charakter der Themes bleiben. Die Uhr fasst die
  Anzeige nur bei neuer Minute an. Neuer Schalter „Bewegung reduzieren“ je Display (`ruhig` aus `/zustand`, Saga ab 3039):
  `html[data-ruhig]` wirkt wie `prefers-reduced-motion`; fehlt das Feld, gilt aus. Der Dienst merkt sich das letzte Theme
  und `ruhig` in `einstellungen.json` und liefert beides schon im ersten HTML (kein kurzes Hell beim Start); beim Trennen
  wird es vergessen. Messskript: `raum/tests/browser/cpu_mess.js` (`SKRIPT=cpu_mess.js sh tests/browser/lauf.sh`).
- **Raumdisplay: Freigabe der Spracherkennung über Saga greift binnen 30 Sekunden (3046):** Das Display übernimmt `hoeren` aus `/zustand`. Zurückgenommene Freigabe: sofort kein Audio mehr an Saga. Neue Freigabe: eine Gegenprobe mit `GET /hoeren`, danach keine zusätzlichen Anfragen. Ältere Server ohne das Feld: wie bisher alle 10 Minuten.
- **Raumdisplay: Antwort satzweise sprechen (3050):** Der Sprach-Rechner teilt die Antwort in Sätze (Abkürzungen wie „z. B.“,
  „ca.“, Zahlen und Uhrzeiten wie „3.5“ und „10.30 Uhr“ bleiben heil; Thai ohne Satzpunkt nach Leerraum bzw. Länge; sehr kurze
  Sätze werden zusammengefasst), synthetisiert den ersten Satz sofort und bereitet die weiteren während der Wiedergabe vor
  (höchstens 1–2 Sätze Vorlauf, eine durchgehende Wiedergabe ohne Lücke). Die Zeit bis zum ersten Ton sinkt so auf die
  Synthese des ersten Satzes. Abbruch (Schließen, Antippen, Timer-Alarm, Sperre, Sprachwechsel) wirkt sofort, auch mitten in einer
  langen Antwort: der Audio-Helfer nimmt „stopp“ jetzt auch bei vollem Wiedergabepuffer und nach „ende“ an, bisher lief eine
  schon gesendete Antwort teils zu Ende. Das Journal nennt bei „Sprachantwort“ die Zeit bis zum ersten Ton und die Synthese des
  ersten Satzes. Der Folgemodus (3045) startet weiter erst nach dem Ende des letzten Satzes.
- **Raumdisplay: Theme per Sprache (3049):** Antwortet Saga auf einen Satz wie „Mach Sayuri an“ mit `zustand_neu: true`, holt das
  Display `/zustand` sofort statt erst im 30-Sekunden-Takt; das neue Theme erscheint also noch während der Ansage. Ältere Server
  ohne das Feld: unverändert.
- **Raumdisplay: Folgemodus (3045):** Nach jeder KI-Antwort hört das Display etwa 5 Sekunden ohne Wake Word weiter zu, sichtbar als
  ablaufender Ring in der Zuhören-Ansicht (alle Themes). Gestartet wird erst, wenn die eigene Sprachausgabe fertig ist. Nicht nach
  Schnellweg-Antworten (Listen, Uhrzeit, Timer) und Fehlern; Stille führt still zurück in den Ruhezustand, Sprache wird normal
  verarbeitet und der Folgemodus gilt danach erneut (höchstens 5 Äußerungen hintereinander, dann wieder Wake Word). Je Display in
  Saga abschaltbar (Feld `folgemodus` in `/zustand`, Standard an; aus = nie ohne Wake Word). Erkennung über das Feld `ki` der
  Sprachantwort; ein älterer Server ohne `ki` verhält sich wie bisher (nur bei Fragen mit „?“).
- **Raumdisplay: „Ich hab dich nicht verstanden“ (3047):** Wird nach dem Wake Word (oder Antippen) keine Sprache erkannt, sagt und
  zeigt das Display das kurz in der Sprache des Displays (ohne Stimme für diese Sprache nur Anzeige) und geht zurück in den
  Ruhezustand. Nicht im Folgemodus und nicht nach „Schließen“.
- **Raumdisplay: abgehakte Punkte bleiben eine Weile stehen (3044, Nachtrag):** Punkte einer Checklisten-Seite, die abgehakt
  wurden (am Display, in der App oder im Web), bleiben durchgestrichen und blasser unter ihrer Rubrik stehen (`erledigt` in
  `/zustand`, Dauer je Display in Saga einstellbar, Standard 1 Stunde), blenden in den letzten 30 Sekunden sanft aus
  (ohne Animation bei `prefers-reduced-motion`) und verschwinden dann; die Restzeit läuft lokal weiter. Ein Tipp auf den
  Punkt hakt ihn wieder auf (`POST /api/oeffnen`, am Server `liste/{id}/oeffnen`). Lesbar in allen fünf Themes; ältere Server ohne
  das Feld zeigen nichts Erledigtes.
- **Raumdisplay: Checklisten-Seiten nach Rubriken (3044):** Gibt Saga eine Seite mit Checklisten frei (`art: "seite"` in
  `/zustand`), zeigt das Display ihre offenen Punkte unter den Überschriften der Seite (`gruppen`); Abhaken, „+ Eintrag“
  und Rückgängig wie bei Listen. Ohne `gruppen` (ältere Server, Datenbank-Listen) bleibt die Anzeige flach; ein Punkt
  ohne Rubrik erscheint am Ende. Bis zu 20 Listen (10 Datenbanken und 10 Seiten).
- **Raumdisplay: Themes Saga, Sayuri, Pergament und Dunkel (3027):** Ruhezustand und Zuhören übernehmen das Theme, das in Saga
  unter Einstellungen › Verbindungen › Raumdisplays gewählt ist (Feld `theme` in `/zustand`). Ohne Angabe oder mit „Hell“ bleibt
  die Oberfläche exakt wie bisher; Einrichtung und Kopplung bleiben immer im Standard. Schriften (Fraunces, Noto Sans Runic,
  Cormorant Garamond, Caveat auf Latein bzw. Runen gekürzt; IM Fell English unverändert wegen Reserved Font Name; alle OFL) liegen im RPM, das Display lädt nichts aus dem
  Netz. Nur CSS/SVG-Animationen, `prefers-reduced-motion` schaltet sie ab; Pergament baut sich nur beim Aufwachen und bei
  geänderten Terminen/Listen einmal auf.
- **Raumdisplay: Nacharbeiten Sprachkette (3019):** „Schließen“ während der Erkennung verwirft den danach eintreffenden Text
  und die Aufnahme (nichts geht mehr an Saga). Kein Upload an Saga, wenn die Spracherkennung über Saga lokal gerade aus ist
  (der Rechner erkennt selbst). `max_s` in `raum.toml` ist auf 1 bis 30 s begrenzt (sonst wird die Rückfall-Aufnahme zu groß und
  der Rechner stürzt ab), mit Meldung im Log. Die Unit des Sprach-Rechners sperrt `/run/dbus` (braucht er nicht) und filtert
  die onnxruntime-Warnungen (cpuinfo, Telemetrie) aus dem Journal; Fehler bleiben sichtbar.
- **Raumdisplay: Nacharbeiten Client (3001):** Wird ein Task während des Speicherns oder Löschens des Tokens abgebrochen (z. B.
  lokales Trennen), wartet er auf den Thread und das Token wird nicht danach doch noch gesetzt. Beim Löschen läuft nur das Entfernen
  im Thread. Ein nicht lesbares Token führt in Aktionen, Einrichtung und „Adresse ändern“ zu einer 503-Meldung statt einem 500.
  Dauerhaft unlesbar: der Abstand der Versuche wächst von 30 s bis 10 min (ein Logeintrag je Versuch), ab dem dritten Versuch steht
  ein Hinweis in der Startansicht. Ein Fehler beim Sichern des Verzeichnisses (Dateisystem ohne fsync für Verzeichnisse) lässt das
  Speichern nicht mehr scheitern. Die gespeicherte Saga-Adresse wird beim Laden erneut geprüft. Der Kopplungs-Link wird mit
  IDN und Punycode gleich verglichen; die Log-Warnung nennt Saga-Adresse des Displays und `BASE_URL`.
- **Raumdisplay: Bildschirmtastatur, Feinschliff (3028):** Die Rücktaste wiederholt, solange man sie hält (nach 0,4 s alle
  70 ms; ein kurzer Tipp löscht weiter genau ein Zeichen). Die Tasten haben mehr Abstand (mindestens 8 px). Eine eingeschaltete
  Umschalt-, Feststell- oder Anzeigen-Taste hat Akzentrand und -schrift statt der Fläche von „Fertig“, und die Sprachtaste
  zeigt nur das Kürzel statt des Globus-Emojis. Die Leertaste ist besser lesbar.
- **Raumdisplay: keine fremde Sprache mit deutscher Stimme mehr (3029):** Fehlertexte, die Saga ohne `sagen`/`sprache` schickt
  (älterer Server: 429 zu viele Anfragen, 500), liest das Display nicht mehr vor, denn sie stehen in der Sprache des Kontos;
  es nimmt einen eigenen deutschen Satz. Der Timer-Name wird nur vorgelesen, wenn er in lateinischer Schrift steht; ein
  Thai- oder russischer Name erscheint im Hinweis, gesprochen wird „Dein Timer ist abgelaufen.“
- **Raumdisplay: Bildschirmtastatur und Felder barrierefrei (3005):** Felder mit Rolle, Namen, Fehlerbeschreibung und Ansage für Screenreader
  (Passwort verborgen), Tastatur per Pfeiltasten, Enter und Leertaste bedienbar (Roving Tabindex), Fokusring nur bei Tastaturbedienung,
  Kontraste nach WCAG AA, Ziele mindestens 44 px. Touch-Verhalten unverändert.
- **Raumdisplay: Stimmen-Slot je Sprache (3022):** Der Sprach-Rechner lädt je Sprache genau eine Piper-Stimme aus
  `/var/lib/saga-raum-modelle/stimmen/<sprache>/` (oder einem festen Pfad in `raum.toml`), nur mit Prüfsumme und
  passender `.onnx.json` (Abtastrate, Sprache des Ordners). Mitgeliefert bleibt nur die deutsche Stimme. Die deutsche
  Stimme liest **nie** mehr Text einer anderen Sprache: Fehlt die Stimme, sagt das Display auf Deutsch „Für Thai habe
  ich noch keine Stimme – die Antwort steht auf dem Display.“ und zeigt die Antwort (in der Sprache des Displays) 30 s
  als Text, mit Thai-Schrift (`Requires: font(notosansthai)`). Bisher fragte das Display ohne Stimme Deutsch an.
- **Raumdisplay: Sprache aus Saga (3018):** `saga-raum` übernimmt die in Saga je Display eingestellte Sprache aus
  `/zustand` (neues Feld `sprache`, dazu `assistent`), meldet sie dem Sprach-Rechner und schickt sie bei
  `POST /sprache` mit. `[sprache] sprache` in `raum.toml` ist nur noch Rückfall für ältere Server; offline bleibt die
  zuletzt gemeldete Sprache. Ein Sprachwechsel beendet das laufende Gespräch.
- **Raumdisplay: Grundgerüst `saga-raum` (2965):** Neuer Dienst für das Saga-Raumdisplay (Ordner `raum/`, RPM `saga-raum`
  mit gehärteter systemd-Unit unter eigenem Benutzer). Koppelt das Display per QR-Code, Code und vier Vergleichssymbolen,
  die das Display selbst aus seinem Schlüssel berechnet (Spezifikation v1 des Servers); übernimmt nach einer verlorenen
  Antwort das neu gelieferte Token und meldet sich danach sofort mit `hallo`. Schlüssel und `sgr_`-Token liegen nur im
  Dienst (`systemd-creds --user`, sonst Datei mit 0600). HTTPS nur zur eingestellten Saga-Adresse, ohne Weiterleitungen;
  auch der QR-Link zeigt immer dorthin (ein abweichender Link des Servers wird nur im Log gemeldet).
  Nur `raum_entkoppelt` löscht das Token; gesperrt, fehlende Anmeldung und unbekannte 401 behalten es und prüfen mit
  wachsendem Abstand neu. Oberfläche unter `http://127.0.0.1:<port>` (Host- und Origin-Prüfung, kein CORS, der Browser
  hält kein Token): Einrichten, Koppeln, „Gekoppelt mit …“ mit „Das bin ich nicht – trennen“, Ruhezustand (Uhr in der
  Zeitzone des Servers, Termine, offene Listeneinträge mit Abhaken und Rückgängig, Platz für Szenen), Gesperrt, Offline.
  Eigene Bildschirmtastatur für alle Felder (Deutsch QWERTZ, Ziffern und alle ASCII-Sonderzeichen plus € § °, Umschalt,
  Feststell, Cursor, Passwort verborgen mit Anzeigen-Taste, Rücktaste löscht ein Graphem, Layouts als JSON).
- **Raumdisplay: Kiosk-Start und Pegel aus dem RPM, Bau nur im Container (3011):** Neue Unit
  `saga-raum-kiosk.service` (nicht automatisch an): echte Anmeldesitzung des Kiosk-Benutzers `raum` auf tty1
  (`PAMName=login`, logind-Sitzung, `user@<uid>` mit PipeWire), wartet auf `127.0.0.1:<port>` und startet
  `cage -d -- firefox --kiosk --private-window`. `Conflicts=` mit `getty@tty1`, `autovt@tty1` und `kmsconvt@tty1`,
  damit kmscon tty1 nicht mehr belegt; nach dem Startlimit kommt `getty@tty1` zur Reparatur. Neuer User-Dienst
  `saga-raum-pegel` setzt Wiedergabe- und Aufnahmelautstärke, Mikro-Boost und Echo-Unterdrückung aus `[pegel]` in
  `raum.toml` (ohne Einträge: keine Änderung). `build-rpm.sh` und `build-rechner-rpm.sh` bauen in einem Wegwerf-Container
  (`podman run --rm`, fedora:45) und nie mehr auf dem Display; Workflow „Raumdisplay (RPM)“ legt die RPMs als Artefakt
  ab (ohne Signatur, ohne Release). Umstieg von der Handfassung: `raum/README.md`.
- **Linux: echte App-Version an den Server (2881):** Die Linux-App meldete fest „Hlidskjalf-Linux/1.0“. Jetzt trägt der
  User-Agent die Version der App, dazu sendet sie den Kopf `X-Saga-App: linux/<version>`. Der Server zeigt sie nur dem Admin
  („Geräte & Apps“), damit vor der strengen 2FA-Sperre sichtbar ist, welche Geräte noch alt sind. Nur Plattform und Version,
  kein Gerätemodell, keine Systemangaben.
- **Linux: Formeln/Rollups mit `rowdep` nach einer Bearbeitung neu laden** (2750): Hängt ein Wert von anderen Zeilen ab (`prev()`/`next()`, Schema `rowdep: true`), lädt die Datenbank nach dem Speichern einer Zelle die Zeilen gebündelt (400 ms, wie im Web) neu, weil sich auch Werte anderer Zeilen ändern; eine ältere Ladeantwort überschreibt nie eine neuere. Die Anzeige nach `rtype` (Zahl, Datum, Häkchen nur lesend, Text, Liste, Fehler als „#Fehler“ mit Erklärung) gab es schon. Android lädt nach jeder Tabellenänderung ohnehin neu und zeigt die Werte bereits nach `rtype`: dort nichts zu ändern.
- **iOS/iPadOS: große Tabellen der vollen Datenbank-Seite bauen Zeilen erst beim Scrollen** (2898): Ab 26 Zeilen scrollt die Tabelle senkrecht in einer
  eigenen, auf die Bildschirmhöhe begrenzten Ansicht (Kopfzeile bleibt oben, Kopf und Zeilen scrollen waagrecht gemeinsam, Spaltenbreiten unverändert),
  statt alle Zeilen auf einmal zu bauen (Hänger bei großen Datenbanken). Kleine Tabellen und die eingebettete 25-Zeilen-Ansicht bleiben wie sie waren.
- **iOS/iPadOS: eingebettete Datenbanken zeigen höchstens 25 Zeilen** (2896): Eine Seite mit einer großen eingebetteten Tabelle
  (141 Zeilen × 14 Spalten) blockierte den Hauptthread rund 11 s, weil alle Zeilen auf einmal gebaut wurden. Tabelle, Liste und
  Galerie zeigen eingebettet nun höchstens 25 Zeilen, das Board 25 Karten je Spalte; darunter öffnet „Alle N anzeigen“ bzw.
  „N weitere“ die volle Datenbank-Seite. Filter, Sortierung und Suche wirken vor der Grenze, die Rechenzeile rechnet über alle
  gefilterten Zeilen. Die volle Seite baut die Listenzeilen erst beim Scrollen (die waagrecht scrollende Tabelle bleibt wie sie
  war), die Tabellenbreite löst bei Änderungen unter 1 pt keinen Neuaufbau mehr aus. Übersetzt in en, es, ru, th.
- **iOS/iPadOS: Hänger des Hauptthreads als „anr“ melden** (2897, Server mit `clientlog1`): Ein leichter Wächter (ein Wecken je
  Sekunde, nur bei aktiver App und nur mit Server-Feature) erkennt, wenn der Hauptthread länger als 2 s nicht antwortet, und meldet
  einen Eintrag je Hänger („ANR: main thread blocked (s3)“, gerundete Sekunden, dazu der grobe Bildschirm) als Fehlerbericht der
  Art `anr` über den bestehenden gedrosselten Weg und als Ereignis `err`/`anr` für „Diagnose senden“. Nichts im Hintergrund oder
  bei Suspend, nichts mit angehängtem Debugger; ältere Server ohne `clientlog1` bekommen nichts.
- **Linux: deutlicher Update-Hinweis bei zu alter App** (2882): Die App liest `min_app_strict` aus `/api/version` und rechnet mit dem Maximum aus `min_app` und `min_app_strict`. Ist sie zu alt, zeigt das Hauptfenster (und die Seite „Zweiter Faktor nötig“) ein Banner ohne Schließen-Knopf mit Knopf „Update“ (Release-Seite). Nach `mfa_setup_required` (403/503) oder 4430 holt die App `/api/version` neu (höchstens einmal je Minute). Unlesbare Versionen und Offline lösen keinen Hinweis aus.
- **Android: deutlicher Update-Hinweis, wenn die App zu alt für den Server ist** (2882): Die nötige Version ist das Maximum aus `min_app` und dem neuen
  `min_app_strict` von `/api/version`. Der Hinweis steht oben, ist nicht wegklickbar (Fehlerfarbe) und hat einen Knopf zum vorhandenen Update-Weg.
  Bei `mfa_setup_required` (403 oder 503) und WebSocket 4430 holt die App `/api/version` neu (höchstens einmal je Minute) und zeigt den Hinweis
  auch auf dem Bildschirm „Zweiter Faktor nötig“; nichts wird gelöscht, niemand abgemeldet. `-rc`, unlesbare Versionen und Offline lösen keinen Fehlalarm aus.
- **iOS/iPadOS und Mac: deutlicher Hinweis „App zu alt“** (2882, `/api/version` mit `min_app_strict`): Die App rechnet
  `nötig` = Maximum aus `min_app` und `min_app_strict` (numerische App-Version, nie die Build-Nummer) und zeigt, wenn sie
  älter ist, oben einen roten, nicht wegklickbaren Balken „Diese App ist zu alt für den Server (nötig: X). Bitte jetzt
  aktualisieren.“ mit dem Hinweis auf Geräteverwaltung bzw. App Store (kein sicherer Link, daher nur Text). Er steht auch über
  „Zweiter Faktor nötig“ (iOS und Mac-Hülle), verdeckt weder Einrichten noch Abmelden. Bei `403`/`503 mfa_setup_required`
  und Live-Sperre holt die App `/api/version` neu (höchstens einmal je Minute). Unlesbare Versionen (`-rc`, Build-Nummer)
  und fehlendes Netz lösen keinen Hinweis aus bzw. lassen den alten Stand; nichts wird gelöscht. Übersetzt in en, es, ru, th.
- **iOS/iPadOS und Mac: gedrosselte Nachforderung im Knoten-Anruf** (2784, HORN-E2E.md Abschnitt 4): fehlt ein Schlüssel oder passt er
  nicht (`nokey` und `auth`), fordert die App nach 2 s (+ 0–1 s Streuung) nach, danach im Fenster 5, 10, 20, 30 s; als Sender sammelt
  sie Nachforderungen 250–500 ms und antwortet je Empfänger höchstens alle 2 s, in einer Anfrage.
- **Android: Schlüssel-Nachforderung im Knoten-Anruf wie im Web** (2784, HORN-E2E §4): Wer einen Sender nicht lesen kann (kein oder
  falscher Schlüssel), fragt gestreut (0–1 s) und mit wachsendem Abstand (5 → 10 → 20 → 30 s) nach; der Sender sammelt
  Anfragen 250–500 ms und antwortet je Empfänger höchstens alle 2 s.
- **iOS/iPadOS und Mac: „Zweiter Faktor nötig“ statt Abmelden** (2786, Server mit `mfagate1`, APP-API „strenge Sperre“):
  Antwortet der Server mit `403 mfa_setup_required` (auch auf `/app/resume`) oder schließt/meldet `4430` bzw.
  `bye {reason: "mfa"}`, bleibt alles erhalten – Geräte-Schlüssel, Zwischenspeicher, Chat. Es wird nichts wiederholt
  (Signal-Warteschlange, Speichern, Live-Kanal ruhen), und die App zeigt „Zweiter Faktor nötig“ mit „Im Browser
  einrichten“ (öffnet die Einrichtung, auf iOS mit `?user=`), „Erneut prüfen“ und „Abmelden“. Zurück im Vordergrund wird
  `/app/resume` erneut versucht; ist die Pflicht erfüllt, geht es normal weiter. Übersetzt in en, es, ru, th.
- **iOS/iPadOS und Mac: Diktat im Ort „Saga“** (2274, K-F, APP-API-KI §15, Server mit `aistt1`): Am Eingabefeld
  (Frage und „Als Auftrag“) gibt es den Knopf „Diktieren“. Gerät zuerst – SpeechAnalyzer mit SpeechTranscriber, Rückfall
  DictationTranscriber, Sprache = App-Sprache; fehlt das Sprachpaket, lädt es das System („Sprachpaket wird geladen …“).
  Kann das Gerät die Sprache nicht, geht die Aufnahme nur dann an den Server (Ogg/Opus bzw. WAV, nur im Speicher), wenn
  der Admin Diktat eingerichtet hat und „Diktat nur auf dem Gerät“ aus ist – sonst gibt es keinen Knopf. Vor dem ersten
  Start und während der Aufnahme steht, wohin die Aufnahme geht; auf dem Server-Weg zeigt der erste Tipp nur diesen
  Hinweis. Zeit, Pegel, „Fertig“/„Abbrechen“, höchstens 60 Sekunden; der Text kommt an die Schreibmarke und wird nie
  von selbst gesendet. Diktierte Aufträge tragen auf der Plan-Karte „Diktiert“ (Mikrofon) und bei Anweisungen an die KI
  ⚠ mit dem Warntext des Servers. Einstellungen › Saga: „Diktat nur auf dem Gerät“. Die Mac-Hülle meldet die Fähigkeit
  `dictate` und erkennt auf dem Mac (keine Aufnahme über die Brücke, nur Text).
- **Android: Diktat im Ort „Saga“** (2274, K-F, APP-API-KI §15): Mikro-Knopf „Diktieren“ (48 dp) im Eingabefeld (Frage
  und „Als Auftrag“, nicht im Teilen-Modus). Gerät zuerst: nur der on-device-Erkenner von Android
  (`createOnDeviceSpeechRecognizer`, ab Android 12; ab Android 13 mit Sprachliste und „Sprachpaket wird geladen …“), nie
  der Cloud-fähige Erkenner. Sonst – Server mit `aistt1`, Diktat eingerichtet, Schalter nicht „nur auf dem Gerät“ – geht
  die Aufnahme nur im Speicher an `POST /api/ai/transcribe` (Ogg/Opus ab Android 10, darunter WAV 16 kHz mono); sonst
  gibt es keinen Knopf. Vor dem ersten Start und während der Aufnahme steht, wohin sie geht („Auf diesem Gerät …“ bzw. der
  Satz des Servers); auf dem Server-Weg zeigt der erste Tipp nur diesen Hinweis. Zeit, Pegel, „Fertig“/„Abbrechen“,
  höchstens 60 s; der Text landet an der Schreibmarke und wird nie von selbst gesendet. Aufträge mit diktierten Teilen
  gehen mit `input: "dictation"`, die Plan-Karte zeigt Mikrofon-Symbol + „Diktiert“ und ggf. ⚠ mit dem Warntext des Servers (du/Sie).
  Einstellungen › Saga: „Diktat nur auf dem Gerät“. Mikrofon-Recht wird erst beim Tippen erfragt.
- **Linux: Zustand „Zweiter Faktor nötig“** (2786, Server mit `mfagate1`): Antwortet der Server mit `403`
  `mfa_setup_required` (auch auf `/app/resume`) oder schließt `/api/collab` mit 4430 bzw. der Live-Kanal mit `bye`
  `mfa`, löscht die App nichts (Geräte-Schlüssel, Zwischenspeicher bleiben), wiederholt nichts und verbindet nicht neu;
  der Abgleich ruht. Eine eigene Seite bietet „Im Browser einrichten“ (mit `?user=`), „Erneut prüfen“ und „Abmelden“.
  Wird das Fenster wieder aktiv, versucht die App `/app/resume` erneut und macht nach erfüllter Pflicht normal weiter.
- **Android: Geteiltes an Saga als Auftrag** (2275, K-G, Server mit `aishare1`, APP-API-KI §14.1): Im Teilen-Dialog
  (Text oder Link aus einer anderen App) gibt es neben „Als Seite“/„Als Aufgabe“ die Option „{Name} soll sich kümmern …“
  – nur mit Aufträgen, Fähigkeit `ai_act` und Einwilligung. Sie führt in den Ort „Saga“: „Als Auftrag“ an, über dem Feld
  „Geteilt: host ×“ und der Hinweis des Servers, wohin der Text geht (`share_notice`); gesendet wird erst auf Tippen,
  auch ohne eigene Worte. Der geteilte Inhalt geht nur als `shared` (bis 20 000 Zeichen), nie als eigene Bitte; die
  Plan-Karte und das Detail zeigen die Herkunft und bei Anweisungen an die KI ⚠ mit dem Warntext des Servers. Nie
  „Passt, los“ von außen – die Freigabe bleibt auf der Plan-Karte.
- **Android: Kurzbefehle „Saga fragen“ und „Auftrag geben“** (2275): langes Drücken auf das App-Symbol öffnet den Ort
  „Saga“ mit leerer Eingabe bzw. „Als Auftrag“ an – es wird nichts gesendet. Statische Kurzbefehle, die Chat-Kurzbefehle
  bleiben unberührt.
- **Android-Widget „Heute“, klein** (2275): „Wartet auf dich“ als Zahl (nie Texte), Tippen öffnet Saga › Aufträge.
- **Android: „{Name} soll sich kümmern …“ aus einer Seite** (2508): im KI-Bereich „Diese Seite“ (nur mit Aufträgen) –
  führt in den Ort „Saga“, „Als Auftrag“ an, über dem Feld „Zur Seite „…“ ×“; Aufträge gehen mit `context.note`.
- **Android: „Deine Bitte“ im Auftrags-Detail** (2531): die Bitte im Wortlaut (`detail.request`), wenn sie nicht nur den
  Titel wiederholt – wie Web und iOS.
- **iPhone/iPad: Saga per Siri und Kurzbefehl** (2275, K-G): „Frag Saga“ (Antwort in Siri, höchstens drei Sätze ohne
  Quellen-Marker; dauert es länger als ~12 s, geht es in der App weiter – die Antwort läuft dabei weiter, nichts wird
  abgebrochen), „Gib Saga einen Auftrag“ (plant gleich bis zur Plan-Karte, Siri sagt „Der Plan liegt in Saga bereit.“
  und öffnet den Ort „Saga“ – aus Siri wird **nie** freigegeben) und „Was steht heute an in Saga“ (liest `sentence` und
  „Wartet auf dich“ aus `/api/ai/today` vor, ohne Sprachmodell; nur mit Fähigkeit `ai`). Alle drei nur entsperrt, ohne
  Einwilligung öffnet sich die App mit dem Kennenlernen; Siri nennt immer „Saga“, nie den Namen der Persona. Sätze in
  de/en/es/th/ru, 7 von 10 Kurzbefehlen. Link `saga://saga` öffnet das Gespräch.
- **iPhone/iPad: Geteiltes an Saga als Auftrag** (2275, K-G, Server mit `aishare1`, APP-API-KI §14.1): Im Teilen-Blatt
  (Text oder Link aus einer anderen App) gibt es unter „Eingang“/„Aufgabe“/„Lesezeichen“ die Option „{Name} soll sich
  kümmern …“ – nur mit Aufträgen, Fähigkeit `ai_act` und Einwilligung (die App gibt sie frei). Die Erweiterung legt nur
  einen lokalen Entwurf ab (höchstens einer, 24 Stunden, nur iPhone/iPad, kein Serveraufruf) und meldet „Saga: Geteiltes
  wartet auf deinen Auftrag.“ (wenn Mitteilungen erlaubt sind, sonst Hinweis im Blatt). Antippen bzw. Öffnen von Saga
  (`saga://share`) übernimmt ihn in den Ort „Saga“: „Als Auftrag“ an, „Geteilt: host ×“, darunter der Hinweis des Servers
  (`share_notice`), Feld „Was soll {Name} damit tun?“; gesendet wird erst auf Tippen, auch ohne eigene Worte. Der Inhalt
  geht nur als `shared`, nie als eigene Bitte (auch nicht nach einer Rückfrage, nie mit einem Rezept); Plan-Karte und
  Detail zeigen die Herkunft und bei Anweisungen an die KI ⚠ mit dem Warntext. Kein Entwurf mehr da: kurzer Hinweis.
  Mac: unverändert ohne die Option.
- **iOS-Widget „Heute“ (2275):** Klein und Sperrbildschirm zeigen „Wartet auf dich“ nur als Zahl (`counts.waiting`, nie
  Texte), Tippen öffnet Saga › Aufträge; im großen Widget ist „Wartet auf dich“ ein Link dorthin.
- **iOS: „{Name} soll sich kümmern …“ aus einer Seite** (2508): im KI-Bereich „Diese Seite“ (nur mit Aufträgen) – führt
  in den Ort „Saga“, „Als Auftrag“ an, über dem Eingabefeld „Zur Seite „…“ ×“; Aufträge gehen mit `context.note`.
- **iOS: „Deine Bitte“ im Auftrags-Detail** (2531): die Bitte im Wortlaut (`detail.request`), wenn sie nicht nur den
  Titel wiederholt – wie im Web.
- **Mitteilungen der Kollegin zu Aufträgen mit Knöpfen** (2270, K-C, `jobpush1`, Push-Nutzlast 3): „Braucht dich“,
  „Erledigt“ und „Hat nicht geklappt“ kommen als Mitteilung aufs Gerät – Titel und Ergebnis (`t1`/`t2`) nur Ende-zu-Ende,
  sonst der neutrale Satz. Knöpfe direkt in der Mitteilung nach der Knopf-Regel K15: „Passt, los“ und „Rückgängig“ nur
  entsperrt (iOS `.authenticationRequired`, Android ab 12 `setAuthenticationRequired`) und nur auf Geräten mit Code,
  „Später“, „Gerade nicht“ und „Ansehen“; kein Textfeld. Der Knopf läuft im Hintergrund (`POST /api/ai/jobs/{id}/act` mit
  dem Geräte-Schlüssel); passt der Stand nicht mehr (409/410), kommt ein ruhiger Hinweis „Bitte in Saga ansehen“, der den
  Auftrag öffnet (`saga://job/<id>`). Abo meldet `detail`/`actions`.
- **iOS (2270):** Die Mitteilungs-Erweiterung wählt die Kategorie aus Zustand und Token (das Push-Relais erlaubt keine
  `category`), Faden `job-<id>`, Ton nach „Beschäftigt ohne Ton“; Auftrags- und Anruf-Kategorien werden gemeinsam
  angemeldet. Kein Banner, wenn der Auftrag gerade offen ist. Einstellungen › Saga › Mitteilungen: „Mitteilungen von
  Marin“, „Inhalt in Mitteilungen“, „Ruhe bis 7:00 · Wieder an“. Mac-Hülle: Links `saga://saga`, `saga://jobs`,
  `saga://job/<id>`.
- **Android (2270):** Zwei feste Kanäle „Braucht dich“ (`saga.jobs.needs.v1`, hoch) und „Rückmeldungen“
  (`saga.jobs.feedback.v1`, normal) in der Gruppe Mitteilungen; `BigTextStyle` mit Persona-Symbol, neutrale Fassung auf
  dem Sperrbildschirm, keine Unterhaltung/Verknüpfung/Blase; Wear OS nur „Später“/„Gerade nicht“, Android < 12 nie
  „Passt, los“/„Rückgängig“. Abgebrochene oder zurückgenommene Aufträge schließen ihre Mitteilung (`job.changed`
  `removed`). Beide Kanäle aus → Bereich „Aufträge“ beim Server aus. Glocken-Einträge `job.*` öffnen den Auftrag.
  Einstellungen › Saga › Mitteilungen wie iOS.
- **iPhone/iPad, Android: Tageszeile „Kurz gesagt“ auf „Heute“** (2271, Server mit `aitoday1`, APP-API-KI §13): Oben
  in „Heute“ nennt eine Zeile bis zu drei Dinge beim Namen – nächster Termin, wichtigste überfällige bzw. heute fällige
  Aufgabe (auch aus Aufgabenquellen), abends der erste Termin von morgen – fertig vom Server, ohne KI berechnet
  („Warum sehe ich das?“). Antippen öffnet nur (Aufgabe, Seite, Termine, Aufgaben), hakt nie ab. ✕ „Gerade nicht“ (auch
  Wischen) lässt die Zeile bis morgen 05:00 auf allen Geräten ruhen; an ihrer Stelle die Pille „Ruhe bis morgen · Wieder
  an“, nach dem dritten ✕ einmal die Frage „Tageszeile ausblenden?“. ⋯ „Tageszeile ausblenden“, Schalter „Tageszeile auf
  „Heute““ unter Einstellungen › Saga. Darunter „Wartet auf dich“ (Aufträge) → Saga › Aufträge. Live über
  `ai.today.changed` (400 ms entprellt). Widget „Heute“ Mittel/Groß mit der Zeile (iOS `privacySensitive`), Klein und
  Sperrbildschirm wie bisher nur Zahlen. Ältere Server: nichts Neues zu sehen.
- **Android: Aufträge nach dem Widerruf erreichbar** (Bugs-DB 2518, wie das Web): Ohne Einwilligung (widerrufen bzw.
  KI umgestellt) zeigt der Bereich „Saga“ bei vorhandenen Aufträgen weiter den Reiter „Aufträge“ – Liste, Detail,
  Abbrechen, Rückgängig – mit dem Hinweis, warum nichts Neues geht; Gespräch und „Als Auftrag“ bleiben gesperrt.
  „Melden“ im Chat bleibt bei Fehlern (zu viele Meldungen, Netz) offen; eine Rückmeldung mit nur einer Änderung zeigt
  nur noch den Knopf „Rückgängig“.
- **Android: „Melden“ für KI-Ausgaben** (Bugs-DB 2507, APP-API-KI §6): Unter jeder fertigen KI-Antwort ein
  unauffälliger Knopf „Melden …“ – im Gespräch des Bereichs „Saga“, an Plan-Karte und Rückmeldung (`where: job`), bei
  „Frag deine Seiten“ (`ask`) und den Seiten-Hilfen (`page`). Dialog wie im Web: Grund, „Antwort der KI mitschicken“
  (vorbelegt, änderbar), Hinweis an die Admins; bleibt bei Fehlern (zu viele Meldungen, Netz) offen, danach „Gemeldet“.
  KI im Chat: die eigene KI-Antwort mit passendem Beleg über „KI-Antwort melden …“ im Nachrichtenmenü.
- **Android: Aufträge im Gespräch** (APP-API-KI §11.7, wie das Web): Umschalter „Als Auftrag“ am Eingabefeld des
  Gesprächs; die Bitte und das Ergebnis stehen im Verlauf und zeigen immer den jetzigen Stand des Auftrags (Plan-Karte,
  Rückmeldung mit „Rückgängig“ oder Zustand + „Ansehen“), Rückfrage mit Chips, Absage mit „Als Aufgabe anlegen“. Der
  Reiter „Aufträge“ zeigt Liste und Detail. Englisch heißen Aufträge jetzt „Jobs“ (Aufgaben bleiben „Tasks“). Rückgängig
  eines inzwischen gelöschten Termins meldet „Schon erledigt – …“.
- **Kontakte einzeln ins Adressbuch des Geräts** (Bugs-DB 2027b, iOS/iPadOS und Android, Server mit `contacts2`): Im
  Kontakt-Detail (Einstellungen › Kontakte) steht „Zu Kontakten hinzufügen“, sobald der Kontakt mindestens eine Nummer
  oder E-Mail-Adresse hat. Der Knopf öffnet den Dialog des Systems vorausgefüllt – iOS die Karte „Neuen Kontakt
  erstellen · Zu vorhandenem Kontakt hinzufügen“ (iPad als Formular-Blatt), Android die Auswahl „Neuer Kontakt“ oder ein
  vorhandener Kontakt der Kontakte-App. Gesichert wird nur dort, durch die Person selbst. Übernommen werden Name für mich
  (sonst Name der Person), Telefonnummern (E.164) und Mails mit Typ (Mobil/Privat/Arbeit/Andere; ohne Typ: Andere) –
  nie die Saga-Adresse (interner Handle), Anrede, Grußform oder Chatinhalte. Saga bekommt keine Kontakte-Berechtigung
  (kein `NSContactsUsageDescription`, kein `READ/WRITE_CONTACTS`), liest das Adressbuch nicht und gleicht nichts ab.
  Mac-Hülle und Linux-App: unverändert.
- **Android: Bereich „Saga“ – Gespräch, Aufträge und „Meine Daten“** (Bugs-DB 2269 K-I Apps, 2267 K-B „Rückmeldung in
  der App“, Konzept K10/K11/K19, M1/M3/M4/M7): Neues Navigationsziel „Saga“ (untere Leiste und Rail hinter „Chats“, feste
  Seitenleiste unter „Heute“), nicht in der Chat-Liste; Kopf „{Persona} · KI“ mit Persona-Bild. Oben die feste Leiste
  „Was du hier schreibst, liest die KI auf …“ mit ⓘ (Details als Blatt). Vor der Einwilligung nur die Kennenlernen-Karte
  (Texte und Host-Hinweis vom Server, „Ja, mit Ideen“ · „Ja, ohne Ideen“ bzw. „Ja, einverstanden“ · „Jetzt nicht“,
  „Mehr einstellen“), auf „Heute“ einmal bis zur Antwort; Einwilligung mit Fassung und Host der Karte, bei 409 neu geladen.
  Danach Reiter „Gespräch“ (Antworten als Strom in der KI-Darstellung, Quellen „aus:“, „Gespräch leeren“) und
  „Aufträge“ (nur mit `jobs`): Auftrag geben, Rückfrage mit Chips, Absage mit „Als Aufgabe anlegen“, Plan-Karte „Passt,
  los · Ändern · Lieber nicht“ mit Klasse je Schritt und „Ich lese dafür …“ (Freigabe nur mit `plan_v` + `plan_hash`,
  409 → neuer Plan), Rückmeldung mit Ergebnis zuerst und „Rückgängig“ je Änderung (nur löschbar: Rückfrage; seitdem
  geändert: „Alte Fassung ansehen“), Liste in 4 Gruppen und Detail mit Zustandswort, Plan, Gelesenem und Protokoll.
  Ab 840 dp Breite stehen Gespräch und Aufträge nebeneinander. Einstellungen › Saga: Anrede (nicht im Englischen),
  Lebhaftigkeit, Ideen, Verlauf, „Meine Daten“ (Einwilligung widerrufen, Export JSON/Markdown teilen, „Alles löschen“
  mit Rückfrage, „Was mein Admin sehen kann“). Alles nur, wenn `/api/ai/status` den Ort meldet (`consent`, `intro`,
  Fähigkeit `ai`); ältere Server: unverändert. Texte de/en/es/ru/th wie im Web.
- **Ort „Saga“ auf iPhone und iPad** (Bugs-DB 2269 K-I + 2267 K-B, wie das Web): Eigener Eintrag „Saga“ in der
  Seitenleiste (nicht in der Chat-Liste), nur wenn der Server ihn für dich meldet (`/api/ai/status` mit `consent`
  und `intro`; ältere Server oder KI aus: nichts zu sehen). Oben die feste Leiste „Was du hier schreibst, liest die KI
  auf …“ mit ⓘ, Kopf „Marin · KI“ mit Persona-Bild. Vor der Einwilligung nur die Kennenlernen-Karte (Texte und
  Host-Hinweis vom Server, „Ja, mit Ideen“ · „Ja, ohne Ideen“ bzw. „Ja, einverstanden“ · „Jetzt nicht“, Details als
  Blatt; geänderter Text oder Host → neu laden). Danach das Gespräch mit der KI (Strom, KI-Darstellung, „aus:“-Quellen,
  „Melden …“, „Gespräch leeren“) und – wenn der Server Aufträge kann – der Umschalter „Als Auftrag“ neben dem Feld:
  Bitte und Ergebnis stehen im Gespräch und zeigen immer den jetzigen Stand – Plan-Karte („Passt, los“ · „Ändern“ ·
  „Lieber nicht“, je Schritt Art und Klasse, „Ich lese dafür: …“, Freigabe nur mit dem gezeigten Plan), Rückfrage,
  Absage mit „Als Aufgabe anlegen“, Rückmeldung (Ergebnis zuerst, „Rückgängig“ je Änderung, bei „nur löschbar“ mit
  Rückfrage, „Das wurde seitdem geändert.“ + „Alte Fassung ansehen“) bzw. Zustand mit „Ansehen“. Segment „Aufträge“:
  Liste in vier Gruppen mit Detail (genaues Zustandswort, Plan, „Was ich gelesen habe“, Protokoll, „Auftrag abbrechen“).
  iPhone: Segment Gespräch/Aufträge; iPad: Aufträge links, Gespräch bzw. Detail rechts. Zähler „wartet auf dich“ an
  der Seitenleiste, Live über `ai.job.changed`. Einstellungen › Saga: Anrede, Lebhaftigkeit, Ideen, Verlauf, Quellen
  und „Meine Daten“ (Einwilligung widerrufen, Export JSON/Markdown teilen, „Alles löschen“ mit Rückfrage, „Was mein
  Admin sehen kann“). Nach einem Widerruf bleiben vorhandene Aufträge im Segment „Aufträge“ erreichbar (ansehen,
  abbrechen, rückgängig – mit Hinweis, warum sie stehen). Deutsch, Englisch, Spanisch, Russisch, Thai; VoiceOver,
  Dynamic Type, hell/dunkel.
- **Widgets sofort aktuell** (Bugs-DB 2188, iOS/iPadOS und Android, Server mit `sub_caps` „widgets“): Ändert sich auf
  einem anderen Gerät (oder im Widget selbst) etwas, das ein Homescreen-Widget zeigt, schickt der Server einen stillen
  Push ohne Inhalt, und die Widgets laden neu – iOS über `content-available` (`WidgetCenter.reloadAllTimelines`),
  Android als Daten-Nachricht über UnifiedPush bzw. die eigene Verbindung (Glance-Widgets per WorkManager). Die Widgets
  merken sich ihr Ziel, die App meldet die Liste (`PUT /api/app/widgets`, nur Seiten-IDs und „Heute“) bei Änderung; das
  Mitteilungs-Abo meldet die Fähigkeit `widgets` (nie über VoIP). Seiten-Karte (iOS) holt nur noch ihre Seite
  (`GET /api/app/page/{id}`, ältere Server: Liste) und lädt Titelbild und Symbol nur neu, wenn sich ihr
  Versionsschlüssel (`cover_v`) ändert. Ohne Push (Mitteilungen aus, älterer Server) laden die Widgets wie bisher nach Plan.
- **Sprechring nur noch in Gruppen** (Bugs-DB 2125, iOS/iPadOS/Mac und Android): Der grüne Ring um Bild bzw. Profilbild erscheint
  nur, wenn mindestens drei verschiedene Personen im Anruf sind – im 1:1 (direkt und über den Knoten) wirkte er nur wie
  Umgebungslicht. Eigene Begleitgeräte zählen nicht als weitere Person; kommt eine dritte Person dazu, erscheint der
  Ring, geht sie, verschwindet er wieder. Sprecher groß, Lautsprechersymbol, VoiceOver „spricht“ und die Markierung in
  der Teilnehmerliste bleiben. Regel wie im Web (`Meeting.speakRingOn`), gemeinsame Testvektoren `speakRing`.
  Android: Meeting-Ansicht, Knoten-Kacheln und Mesh-Kacheln; TalkBack „spricht“ bleibt.
- **Apple-Mitteilungen Ende-zu-Ende, bereit fürs Push-Relais** (Bugs-DB 2262, iOS/iPadOS): An Server mit
  `pushrelay1` (`server.apns_e2e`) schickt die App beim Mitteilungs-Abo einen eigenen Schlüssel je Server und ihre
  App-ID; der Server verschlüsselt jede Mitteilung, Apple und das Push-Relais sehen nur „Saga – Neue Mitteilung“. Neue
  Erweiterung `HlidskjalfNotify` entschlüsselt und zeigt Titel und Text wie bisher (Faden, Ton, Anrufe mit
  Annehmen/Ablehnen); was sie nicht lesen kann, erscheint als neutraler Platzhalter. Anrufe über PushKit und stille
  Mitteilungen werden in der App entschlüsselt. Schlüsselwechsel alle 30 Tage, beim Abmelden gelöscht. Einstellungen ›
  Mitteilungen: Schalter auch für Server, die nur über das Relais zustellen; ist es gestört, Hinweis „Mitteilungen ans
  iPhone sind gerade gestört – Saga zeigt alles in der Glocke.“ Server vor 2.6: alles wie bisher. Signierung: neue
  App-ID `<App-ID>.notify`; `build-adhoc.sh`/`build-testflight.sh` bauen ohne die Erweiterung weiter, wenn nur deren
  Profil fehlt (Warnung; nur wenn jede Fehlerzeile die Erweiterung betrifft), `SAGA_NOTIFY=0` erzwingt das. Ein Build ohne
  die Erweiterung legt ein Abo, das der Server noch verschlüsselt beliefert, neu an (sonst kämen nur Platzhalter).
- **Kontakte in iOS/iPadOS** (Bugs-DB 2027a-5, wie das Web): Einstellungen › „Kontakte“ zeigt das Adressbuch – Personen
  aus gemeinsamen Chats und eigene Kontakte – mit Suche (Name, Nummer, E-Mail). Detail mit fester Saga-Zeile und
  „Nachricht“ (öffnet den Direkt-Chat), Telefonnummern (`tel:`) und E-Mail-Adressen (`mailto:`) mit Typ (Mobil, Privat,
  Arbeit, Andere), Anrede (du/Sie) und Grußform. Bearbeiten: „Name für mich“ (nur im Adressbuch, nicht in Chats),
  Anrede, Grußform, Nummern und Mails; anderswo geändert (409) → neuer Stand, die Eingabe bleibt; schon bei einem
  anderen Kontakt vorhanden → „Zum anderen Kontakt“. „Neuer Kontakt“ (Name + Nummer oder Mail), „Kontakt löschen“ mit
  Rückfrage. Landesvorwahl für Nummern mit 0: Konto-Einstellung, Vorschlag aus der Region des Geräts. In „Neue
  Unterhaltung“ und „Mitglied hinzufügen“ hat das Kontakt-Menü „Kontakt bearbeiten …“. Live-Abgleich
  (`contacts.changed`). Braucht Saga mit `contacts2`; ältere Server: alles wie bisher.
- **Android: Kontakte (Adressbuch)** (Bugs-DB 2027a-6, wie das Web): Einstellungen › Daten & Dienste › „Kontakte“ –
  Liste mit Suche (Name, Mail, ab 3 Ziffern auch Nummern; zuletzt zuerst), Detail mit fester Saga-Zeile aus dem
  gemeinsamen Chat und „Nachricht“, Nummern zum Anrufen (Telefon-App, `ACTION_DIAL`) und Mails (`mailto:`), Bearbeiten
  („Name für mich“ – nur im Adressbuch, nicht in Chats –, Anrede —/du/Sie, Grußform, Nummern und Mails mit Typ Mobil/Privat/
  Arbeit/Andere), „Neuer Kontakt“ (nur Nummern/Mails; Saga-Adressen entstehen nur aus gemeinsamen Chats) und „Kontakt
  löschen“ mit Rückfrage. Landesvorwahl für Nummern ohne + als Konto-Einstellung, Vorschlag aus der Region des Geräts.
  Anderswo geändert (409) → neuer Stand, Eingabe bleibt; doppelte Nummer/Mail → Hinweis mit „Diesen Kontakt öffnen“.
  „Kontakt bearbeiten …“ auch im Kontakt-Menü von „Neue Unterhaltung“ und „Mitglied hinzufügen“; Live `contacts.changed`
  lädt neu. Braucht Saga mit `contacts2`; ältere Server: alles wie bisher.
- **Kontakte in der Linux-App** (Bugs-DB 2027a-7, wie das Web): Einstellungen › Kontakte mit Suche (entprellt) und Liste
  (zuletzt zuerst) – Personen aus gemeinsamen Chats und selbst angelegte Kontakte. Detail mit fester Saga-Zeile und
  „Nachricht“ (Direkt-Chat), Telefonnummern (`tel:`) und E-Mail-Adressen (`mailto:`) zum Anrufen, Schreiben und Kopieren,
  Anrede und Grußform. Bearbeiten: „Name für mich“ (nur im Adressbuch, nie in Chats), Anrede —/du/Sie, Grußform, Nummern
  und Mails mit Typ (Mobil, Privat, Arbeit, Sonstige); anderswo geändert (409) → aktueller Stand geladen, Eingabe bleibt;
  doppelte Nummer/Mail → Hinweis mit „Kontakt zeigen“. „Neuer Kontakt“, „Kontakt löschen“ mit Rückfrage, Landesvorwahl
  für nationale Nummern (Vorschlag aus der Region des Rechners), Live `contacts.changed`. „Kontakt bearbeiten …“ im
  Kontaktmenü von „Neue Unterhaltung“ und „Mitglied hinzufügen“. Braucht Saga mit `contacts2`; ältere Server: alles wie
  bisher.
- **Eigener Status in der Linux-App** (Bugs-DB 2029-8, wie das Web): Klick auf das eigene Profilbild zeigt den Status
  (Punkt am Bild, wenn nicht verfügbar); „Mein Status“ setzt Verfügbar / Beschäftigt / Nicht stören mit Dauer (1 Stunde,
  bis morgen 7:00, bis ich es ausschalte) und eigenem Text (bis 80 Zeichen), zeigt ehrlich, was gerade wirkt (Ablauf,
  Ruhezeit, im Anruf), und übernimmt still einen anderswo geänderten Stand (409). Einstellungen › Erreichbarkeit:
  Ruhezeiten, Sammelmeldung, Erwähnungen, Anrufe während eines Gesprächs, „Im Anruf“ zeigen, „Beschäftigt“ ohne Ton,
  wiederholte Anrufe und Ausnahmen. Chat-Partner zeigen ihren Status in der Liste (Abzeichen) und im Chat-Kopf; vor dem
  Anruf bei „Nicht stören“ die Rückfrage „Trotzdem anrufen?“, bei „Im Anruf“ der Hinweis „klopft an“. Anklopfen
  (`waiting1`) klingelt nicht, sondern zeigt eine Leiste mit „Ablehnen“ (besetzt) und – bei einem eigenen laufenden
  Gespräch – „Beenden und annehmen“ (nimmt erst nach bestätigtem Ende an); zurückgehaltene Anrufe zeigen eine stille
  Leiste (ohne „Annehmen“, wenn woanders telefoniert wird); Chat-Eintrag „Verpasster Anruf (Nicht stören)“;
  Sammelmeldung nach „Nicht stören“ nur mit Zahlen. Braucht Saga mit `userstatus1`/`waiting1` (Server `fedec6a`); ältere
  Server: alles wie bisher. Kopplung an „Nicht stören“ des Desktops folgt später.
- **Android: eigener Status „Verfügbar / Beschäftigt / Nicht stören“** (Bugs-DB 2029-7, wie das Web): im Kontomenü
  Punkt + Zustand, Blatt „Mein Status“ (1 Stunde, bis 7:00, bis ich es ausschalte, eigener Text ≤ 80 Zeichen; anderswo
  geändert → Stand übernommen), Einstellungen › Benachrichtigungen › „Erreichbarkeit“ (Ruhezeiten, Anklopfen,
  Wiederholungsanruf, Ausnahmen) und Schalter „System-Nicht-stören übernehmen“ (Standard aus, meldet nur an/aus). Status
  von Chat-Partnern als Abzeichen in der Liste und Chip im Chat-Kopf, Rückfrage vor dem Anruf bei „Nicht stören“.
  Anrufe: Anklopf-Leiste im Gespräch („Beenden und annehmen“ erst nach bestätigtem Ende), stille Leiste bei
  zurückgehaltenen Anrufen, „Klopft an …“ beim Anrufen, „Verpasster Anruf (Nicht stören)“, Sammelmeldung nur mit Zahlen.
  Braucht Saga-Server mit `userstatus1`/`waiting1`; ältere Server: keine Änderung.
- **Eigener Status in iOS/iPadOS: Verfügbar / Beschäftigt / Nicht stören** (Bugs-DB 2029-6, wie das Web): Einstellungen ›
  „Mein Status“ setzt Zustand, Dauer (1 Stunde, bis morgen 7:00, bis ich es ausschalte) und einen Text (≤ 80 Zeichen);
  angezeigt wird, was wirkt (Ablauf, Ruhezeit, im Anruf), am Kontoknopf ein Punkt. Neuer Abschnitt „Erreichbarkeit“
  (Ruhezeiten, Sammelmeldung, Anklopfen/Besetzt, „Im Anruf“ zeigen, Mitteilungen bei „Beschäftigt“, wiederholte Anrufe,
  Erwähnungen, Ausnahmen). Der Status von Chat-Partnern steht als Abzeichen in der Chat-Liste und als Chip im Chat-Kopf;
  bei „Nicht stören“ fragt die App vor dem Anruf nach. Anklopfen: ein zweiter Anruf im Gespräch erscheint als Leiste
  („Ablehnen“ / „Beenden und annehmen“, erst nach bestätigtem Ende) statt als zweiter CallKit-Anruf; zurückgehaltene
  Anrufe als stille Leiste; „Verpasster Anruf (Nicht stören)“ im Chat; Sammelmeldung nur mit Zahlen. Fokus-Filter
  „Saga-Status“ sendet nur Zustand und Quelle (nie den Namen des Fokus). Braucht Saga mit `userstatus1`/`waiting1`
  (Server `fedec6a`); ältere Server: nichts davon sichtbar, Anrufe wie bisher.

- **Leere Zustände mit nächstem Schritt und „Erste Schritte“** (Bugs-DB 2031, iOS/iPad, Android, Linux – wie das Web):
  Wo eine Liste leer ist (Heute, Aufgaben, Termine, Datenbank, Seiten, Mit mir geteilt …), steht ein kurzer Satz, was
  hier erscheint, und **ein** Knopf zum nächsten Schritt („Aufgabe notieren“, „+ Neuer Eintrag“, ohne verbundenen
  Kalender „Kalender verbinden“). Beim ersten Anmelden fragt die App einmal „Möchtest du eine kurze Einführung?“ – Ja legt
  die Seite „Erste Schritte“ mit Häkchenliste an und öffnet sie, Saga hakt Erledigtes selbst ab; Wegklicken zählt nicht
  als Nein. Unter Einstellungen › Info: Stand „n von 5 erledigt“ und „Erste Schritte öffnen/anlegen“. Braucht Saga mit
  `/api/first-steps` (Server ab 2.5.1-rc, `909180d`); ältere Server: keine Frage, keine Änderung.

### Geändert

- **Anrufe über Knoten wechseln unter Last seltener hin und her** (Bugs-DB 2202, iOS/Android, wie das Web): Der aktuelle
  Knoten wird beim Vergleich mit derselben frischen Probe gemessen wie die anderen – vorher zählten die eigenen Pings,
  die unter Last aufgebläht sind. Meldet die Kamera bzw. der Kodierer eine CPU-Grenze (`qualityLimitationReason` „cpu“
  oder gemessene CPU-Grenze der Kamera), gibt es bis 30 s danach keinen Wechsel wegen „besser“; erlaubt bleibt nur der
  Rückweg vom Tunnel-Knoten auf einen Knoten mit UDP. Abbruch und Leeren eines Knotens wirken weiter sofort. Die Apps
  halten dadurch etwas öfter als das Web, weil sie auch kurze CPU-Grenzen zwischen zwei Messungen sehen.
- **KI-Antworten im Assistenten formatiert** (Bugs-DB 2248, iOS/Mac, Android, Linux): Absätze, Listen (• bzw. 1.),
  Überschriften, **fett** und `code` erscheinen wie im Web statt als rohe Zeichen; Quellen `[n]` bleiben antippbar.
  Es gilt dieselbe feste Teilmenge wie auf dem Server (`docs/ki-markdown-vektoren.json` aus dem Repo saga, in allen
  Apps als Testvektoren). Im Chat formatiert schon der Server die Antwort in die Chat-Formatierung um – dort ändert
  sich in den Apps nichts.

- **Ein Update-Kanal bis zur stabilen Linie** (Bugs-DB 2333): Der Update-Hinweis unter „Info“ (iOS, Android, Linux,
  Mac) liest nur noch `testing.json` und meldet jede neue Version aus `main` – Testversion wie Release, verglichen nach
  SemVer (2.5.0 < 2.5.1-rc.1 < 2.5.1). Das Selbst-Update der Mac-App (Sparkle) liest für alle DMGs `appcast.xml`. Die
  CI schreibt beim Release zusätzlich `testing.json`; `stable.json` (nur Releases) bleibt für Apps von vor dieser Änderung (bis 2.5.0
  bzw. Testversionen bis 2.5.1-rc.3), die noch nach Kanal lesen. `appcast-rc.xml` wird nicht mehr geschrieben.

- **Android: Anrufe über den Anruf-Knoten ohne „experimentell“** (Bugs-DB 2263-7): Marke und Hinweis „getestet mit
  bis zu 4 …“ in Teilnehmerliste und Verbindungsdetails entfernt. Die reservierten Anruf-Signale `dtmf` und `svc-join`
  (kommen mit 3.0) werden still ignoriert – kein Zustand, kein Schlüssel, keine Übernahme.
- **Linux: Hinweis „Anrufe über den Anruf-Knoten – experimentell“ entfernt** (Bugs-DB 2263-8): Einstellungen › Info ›
  Hilfe zeigt nur noch „Diagnose senden“. Anrufe laufen in der Linux-App im Browser, die Grenzen kommen vom Server.
- **iOS/iPadOS: Anrufe über den Anruf-Knoten ohne „experimentell“** (Bugs-DB 2263-6): Marke und Hinweis „getestet mit
  bis zu 4 …“ in Verbindung und Teilnehmerliste entfernt. Die reservierten Anruf-Signale `dtmf` und `svc-join` (kommen mit
  3.0) werden still ignoriert. Das Prüfpaket ChatVectors baut wieder (Bugs-DB 2424).

### Behoben

- **Linux: Kopplung per QR-Code/Link wartet auf „Zulassen“ im Web (3660):** Die App sendet `confirm` und `platform`; antwortet der
  Server mit 202, zeigt sie „Bitte im Browser bestätigen“ (mit Gerätename und Abbrechen) und fragt im Hintergrund alle `interval`
  Sekunden bei `app/pair/poll` nach, ohne die Oberfläche zu blockieren. Bei 200 geht es wie bisher weiter; bei 403, 409, 410 und 426
  erscheint der Text des Servers. Das Warten endet nach 90 s, bei „Abbrechen“ und beim Schließen des Fensters. Ein älterer Server, der
  sofort 200 antwortet, funktioniert unverändert.
- **iOS/macOS: QR-Kopplung wartet auf „Zulassen“ im Browser (3660):** Wer den QR-Code abfotografiert, bekommt ohne Zulassen auf dem Gerät, das
  den Code zeigt, keinen Zugang mehr. Die App sendet `confirm` und `platform` und zeigt „Bitte im Browser bestätigen“ mit Gerätename und
  Abbrechen; sie fragt alle paar Sekunden nach (`app/pair/poll`) und meldet sich erst bei „Zulassen“ an. Abgelehnt, Konflikt (zwei Geräte
  haben gescannt), abgelaufen oder App zu alt: verständliche Meldung mit dem Text des Servers. Geht die App in den Hintergrund (Link auf
  demselben Gerät, im Browser zulassen), pausiert die Abfrage und läuft bei der Rückkehr weiter, solange die Frist (`expires_in`, sonst 90 s)
  läuft; nach Fristende wird nicht mehr abgefragt. Ein Server ohne die Bestätigung (antwortet sofort mit Token) funktioniert wie bisher.
  Gilt für die iPhone/iPad-App und die Mac-App. Logikreihe `ios/Tests/Logic/PairPollTests.swift`.

- **iOS und Android: Beitritt zu einem Anruf nach „Zu viele Anrufe“ (429) wird einmal wiederholt (3627):** Bisher endete der Beitritt
  (`/join`) bei 429 sofort mit einem Fehler, etwa bei wackligem Netz mit mehreren Wiedereintritten je Minute. Jetzt wartet die App
  `retry_after` des Servers ab (fehlt der Wert oder ist er ungültig, 0 oder negativ: 3 s), zeigt im Anruf „Zu viele Beitritte – Beitritt
  wird gleich wiederholt …“ und versucht es genau einmal erneut. Nennt der Server mehr als 15 s, kommt sofort die bisherige Meldung; ein
  zweites 429 ebenso. Wer in der Wartezeit auflegt, bekommt keine Wiederholung. Gilt für Mesh und Knoten, Wiedereintritt und Annehmen
  (wie im Web, 2785). iOS: `Tests/Logic/JoinRetryTests.swift`, Android: `JoinRetry3627Test`.

- **Linux: späte Chat-Antwort landet nach Kontowechsel nicht mehr im neuen Konto (3411):** Meldet man sich ab und auf demselben Server als
  andere Person an, während der Abruf von `api/chat/me` noch läuft, ersetzte die späte Antwort den Chat-Stand (Geräte, Datenschutz) des neuen
  Kontos. Sie wird jetzt verworfen. Reihe `linux/tests/test_receipts.py`.
- **Raumdisplay: Abgehakte Punkte blitzen in den letzten 30 Sekunden nicht mehr wieder auf (3175):** Die Listen wurden bei jedem Zustand vom
  Dienst neu gezeichnet; die abgehakte Zeile verlor dabei das Verblassen, sprang auf volle Deckkraft und blendete erneut aus (mit
  laufendem Player alle 10 s). Jetzt werden die Listen nur noch bei echten Änderungen neu gebaut; auch dann setzt das Verblassen dort an,
  wo es steht. Alle Themes. Browser-Reihe `raum/tests/browser/raum_ui.js`.
- **Linux: „Kontakt bearbeiten …“ meldet bei Netzfehler nicht mehr „Kontakt nicht gefunden“ (2402):** Nur eine 404-Antwort gilt als
  „nicht gefunden“. Scheitert das Laden am Netz, zeigt die App den Netzfehler-Hinweis. Beide Meldungen stehen jetzt im Fenster;
  bisher erschienen sie im sofort schließenden Dialog und waren nicht zu lesen. Schließt man den Dialog vor der Antwort, kommt keine Meldung mehr.
  Das Trennen der Kontakte- und Erreichbarkeitsseite beim Schließen des Einstellungsdialogs war schon mit 2344 behoben.

- **iOS: Anruf über den Knoten zeigt „verbunden“ erst, wenn jemand abgenommen hat (3294):** Bisher stand schon nach etwa einer Sekunde die
  Laufzeit da (und CallKit meldete „verbunden“), während noch das Freizeichen lief. Jetzt bleibt es als Anrufer bei „Klingelt …“, bis
  jemand anderes (nicht ein eigenes Gerät) im Raum ist, also dieselbe Bedingung wie beim Ende des Freizeichens; Laufzeit, Verlauf und
  CallKit zählen erst ab da. Annahme, Beitritt und Wiederverbinden mitten im Gespräch sind unverändert.
- **Android: Anruf über den Knoten gilt erst als verbunden, wenn jemand beigetreten ist (3294):** Der Anrufer sah bisher nach etwa
  einer Sekunde „verbunden“ mit laufender Dauer, während noch das Freizeichen lief; die Dauer im Systemverlauf zählte die Klingelzeit mit.
  Jetzt bleibt es bei „Klingelt bei den anderen …“ ohne Dauer und ohne Telecom „active“, bis ein anderer Teilnehmer in der Liste steht
  (dieselbe Bedingung wie beim Ende des Freizeichens; eigene Geräte zählen nicht). Angerufene Seite, Wiederverbinden und direkte Anrufe
  bleiben unverändert.
- **Raumdisplay: Abbruch der Wiedergabe kommt bei Saga als Fehler an (3229):** Endete ein Strom mit Fehler (Abriss, Autoplay
  blockiert), während noch eine ältere Meldung (z. B. „buffering“) unterwegs war, löschte deren Quittung den Fehler; Saga bekam dann
  „idle“ ohne Fehler und hielt den Strom für sauber beendet. Jetzt löscht nur die Quittung der idle-Meldung, die den Fehler getragen hat.
  Reihe `raum/tests/test_wiedergabe.py`.
- **Linux: Lesezeichen-Logo erst beim Speichern hochladen, Größe vor dem Lesen prüfen (3392):** Ein gewähltes Logo wird nur noch
  gelesen und mit Vorschau in der Zeile „Logo“ gezeigt; hochgeladen wird es erst mit „Add“/„Save“. „Cancel“ lässt damit keine
  unbenutzte Datei mehr im Konto. Scheitert das Hochladen beim Speichern, bleibt der Dialog mit der Fehlermeldung offen und das
  Lesezeichen unverändert. Dateien über 2 MB werden anhand der Dateigröße abgelehnt, ohne sie in den Speicher zu laden. Reihe
  `linux/tests/test_bookmarks.py`.
- **Raumdisplay: Karte zum Nachlesen nur mit Hinweis lesbar statt leeres Feld (3207, Display-Teil):** Brachte ein älterer
  Server eine Karte ohne Zutaten und ohne Schritte, stand der Hinweis klein im Kopf über einer leeren Fläche. Jetzt steht er in
  diesem Fall groß im Inhaltsbereich (Schrift wie die Listen); mit Zutaten oder Schritten bleibt alles wie bisher. Browser-Reihe
  `raum_ui.js`.
- **Raumdisplay: Aktivierungswort aus Saga wirkt, verfügbare Modelle werden gemeldet (3188, Display-Teil):** Das Display hörte
  immer auf das fest eingestellte „Hey Jarvis“; das Feld „Aktivierungswort“ in Saga kam gar nicht an. Jetzt meldet der
  Sprach-Rechner seine Wake-Word-Modelle (Ordner des Standard-Modells, nur mit Prüfsumme), `saga-raum` schickt sie Saga mit
  `hallo` (`wachwoerter`, `wachwort`). Ein `wake_word` aus `/zustand` wählt das passende Modell (Wechsel im Hintergrund, ohne
  Neustart); ohne passendes Modell gilt das Standard-Modell, mit Warnung im Journal. Ältere Server (ohne `wake_word`) und
  ältere Rechner ändern nichts. Saga muss `wake_word` in `/zustand` liefern und die Liste aus `hallo` speichern (eigener Schritt).
- **Raumdisplay: Mikrofon aus übersteht eine unlesbare Einstellungsdatei, Schreibfehler werden gemeldet (3227):** War
  `<zustand>/einstellungen.json` vorhanden, aber kaputt, galten leere Werte – das Mikrofon war wieder an, obwohl es am Display
  ausgeschaltet worden war (fail-open; mit fester Saga-Adresse in `raum.toml` hörte es tatsächlich zu). Jetzt startet es in
  diesem Fall aus (auch bei einem unsinnigen Wert für `mikro_aus`), mit Logeintrag; fehlt die Datei ganz, bleibt es wie bisher an.
  Scheiterte das Schreiben (Rechte), stand „Mikrofon aus“ in der Kopfzeile, nach einem Neustart war es aber wieder an. Jetzt
  zeigen Hinweis und Kopfzeile „nicht dauerhaft gespeichert“ (auch beim Noten-Schalter ein Hinweis), bis ein Schreiben gelingt.
  Nebenbei: In einem Layout ohne passenden Nachbarn steht bei ausgeblendeten Playern „Player ausgeblendet“ statt „Keine Geräte
  freigegeben“. Tests: `test_raum.py`, `test_sprache.py`, Browser-Reihe `kopfzeile.js` (Schreibfehler über die Bühne).
- **Raumdisplay: keine angeschnittene HA-Kachel unter dem Player (3216):** In einer kleinen Kachel „Zuhause“ (2×1, 1×1) mit
  Player stand die erste Home-Assistant-Kachel darunter nur zum Teil da (gemessen 12–67 % sichtbar, Text halb abgeschnitten), obwohl
  der Kopf schon „+1 weitere“ zeigte. Ursache: Die Reihenhöhe hielt immer mindestens eine Reihe (72 px), auch wenn der Platz unter dem
  Player kleiner war, und vermessen wurde nur bei anderer Lage, Anzahl oder Fenstergröße, nicht wenn der Player dem Raster Platz
  nimmt. Jetzt zählt auch die Höhe des Rasters; passt keine ganze Reihe, ist das Raster unsichtbar (nicht antippbar, nicht im
  Fokus) und alle Kacheln stehen in „+N weitere“. Browser-Reihe `karussell.js` misst den sichtbaren Anteil jeder HA-Kachel (nur 0
  oder 100 %) für 2×1 und 1×1, mit einem und fünf Aktoren, mit und ohne Player, in allen Themes und bei 1280×800.
- **Anrufe: Freizeichen verstummte nach einem Ton (iOS, Android, 3141):** Bei einem 1:1 über einen Knoten (Server ab Werk)
  ist das eigene Gerät schon beim Klingeln mit dem Knoten verbunden; das beendete das Freizeichen. Jetzt endet es erst,
  wenn jemand anderes beigetreten ist (Teilnehmerliste), beim Abbrechen oder Ende. Gleicher Fix im Web (Server-Repo).
- **Raumdisplay: Bibliothek – Beschriftung der Kacheln ganz sichtbar, Albumname statt „Künstler -“ (3245):** In den Reitern
  Playlists und Alben brach ein langer Titel auf eine zweite Zeile um, die unter dem Untertitel verschwand; der Untertitel war
  unten abgeschnitten. Weil Music Assistant Alben als „Künstler - Album“ liefert, sah man vom Albumnamen fast nichts, und
  „Infinite Mix (favorites)“ und „(library)“ waren nicht zu unterscheiden. Jetzt misst die Liste die Höhe von zwei Titelzeilen und
  Untertitel an einer unsichtbaren Messkachel (je nach Theme und Schrift, auch wenn eine Schrift erst später lädt), Titel und
  Untertitel schrumpfen nicht mehr. Bei Alben und Titeln der Form „X - Y“ wird am ersten „ - “ getrennt: Y ist der Titel, X der
  Untertitel (der Albumname darf selbst „ - “ enthalten); ohne „ - “ bleibt es wie bisher. Playlists behalten den Untertitel
  „Playlist“ (Suche und Drill-down mischen Arten, die Zeile ist ohnehin frei). Ansage und Toast „Spielt: …“ nennen weiter den
  vollen Namen. Listenzeilen (Titel, Suche) werden bei Bedarf etwas höher, damit ein zweizeiliger Titel samt Untertitel passt.
  Browser-Reihe `bibliothek.js` prüft die Begrenzungsrechtecke in allen Themes bei 1800×1200 und 1920×1280.
- **Raumdisplay: Zweiter Finger verstellt beim Wischen keinen Regler mehr (3224):** Tippte während eines Wischens im
  Karussell ein zweiter Finger auf den Lautstärke-Regler der Karte, nahm der Regler ihn an und schickte den Wert unter dem
  Finger. Weil die Karte dabei verschoben ist, war das ein falscher Wert (auf der Testbühne 76 % statt 25 %, je nach Lage bis
  100 %). Jetzt nimmt kein Regler (Lautstärke, Spulbalken) während eines Wischens einen Finger an. Umgekehrt startet ein zweiter
  Finger kein Wischen, solange ein Regler gezogen wird; es zählt der Wert unter dem ersten Finger.
- **Raumdisplay: Player-Karussell lässt sich mit dem Finger wischen, Stecknadel per langem Druck (3219):** Am Touchscreen
  wechselte der Player nur über die Pfeile, ein Wisch blieb nach dem ersten Schritt stehen. Ursache: Bei Touch hält der Browser
  den Finger zuerst am getroffenen Element (Titel, Cover); übernimmt das Karussell ihn beim Wischen, steigt dessen
  `lostpointercapture` bis zum Karussell auf und wurde als Abbruch gewertet. Jetzt zählt nur noch der Verlust am Karussell
  selbst. Zweite Ursache, nur in Firefox: Bleibt der Finger 0,5 s still, meldet Firefox ein Kontextmenü und bricht den Finger ab.
  Deshalb hielt langes Drücken die Stecknadel nie fest, und wer vor dem Wischen oder am Regler kurz verweilte, verlor den Zug.
  Karussell und Vollbild verhindern das Kontextmenü jetzt. Mit der Maus trat beides nicht auf, daher waren die Browser-Tests
  grün; sie wischen und halten jetzt zusätzlich mit echten Touch-Ereignissen (Chromium). Nachgestellt in Firefox 161 unter
  cage mit einem virtuellen Touchscreen.
- **Raumdisplay: Bildschirmtastatur verdeckt „Weiter“ nicht mehr, Rücktaste stoppt beim Fokusverlust, Uhr folgt der
  Systemzone (3064, aus der Prüfung von 3028/3039):** Öffnet sich die Tastatur, scrollt das Display die Knopfreihe unter dem
  Feld („Weiter“ beim Einrichten, „Verbinden“ im WLAN-Dialog) mit ins Bild, soweit das Feld dabei sichtbar bleibt (gemeldet
  bei 1280×800 mit einem Streifen von etwa 15 px; auf der Testbühne bei 1024×600 vorher 20 px sichtbar, jetzt ganz). „Fertig“ schließt weiter nur die Tastatur und sendet nichts ab, wie in
  allen Dialogen. Verliert das Fenster beim Halten der Rücktaste den Fokus (`blur`) oder wird es verdeckt
  (`visibilitychange`), endet die Wiederholung sofort; vorher konnte sie das Feld bis zum Anfang leeren. Schickt der Server
  keine `zeitzone`, liest die Uhr die Systemzone jede Sekunde neu (etwa 30 µs) und baut ihren Formatierer bei einem Wechsel
  neu, statt die Zone vom Start zu behalten.
- **Raumdisplay: Kiosk-Menü › Konto zeigt wieder den Raum (3077):** Ohne eigenen Namen schickt Saga (ab 3056) den Namen
  leer; im Menü stand dann nur „Person“. Jetzt „Person · Küche“ (Name, sonst Raum). Browser-Test koppelt wie Saga ab 3056
  ohne Namen und prüft Menü und Kopfzeile.

- **Raumdisplay: Helligkeit automatisch, Restfälle (3078):** Startet `saga-raum-licht` im gedimmten Zustand neu (Absturz,
  `kill`, Neustart des Geräts), während `saga-raum` dauerhaft weg ist, geht es nach 2 Minuten ebenfalls einmal zur
  Ausgangshelligkeit zurück (vorher blieb das Display dunkel). Ist die Zustandsdatei nicht speicherbar, gilt bei „aus“ und
  am Ende mindestens 50 % des Maximums (nach einem Absturz wäre der Startwert schon gedimmt); ein absichtlich dunkles
  Display mit funktionierender Zustandsdatei bleibt unverändert. Das Vertrauen in den Lichtsensor übersteht einen Neustart
  von `saga-raum` (`helligkeit_sensor_bis` in `einstellungen.json`, höchstens stündlich geschrieben): im dunklen Raum gilt
  danach abends weiter die Mindesthelligkeit statt der Uhrzeit-Kurve. Ein Update startet `saga-raum-licht` bewusst nicht
  neu (das Beenden stellt die Ausgangshelligkeit her, nachts wäre das Display sonst kurz hell).
- **Android: strenge Sperre „zweiter Faktor verlangt“** (2786, APP-API „Verlangter zweiter Faktor“): `403` mit `code: mfa_setup_required`
  (auch auf `/app/resume`) und WebSocket-Schließcode 4430 melden nicht mehr ab und löschen nichts (Geräte-Schlüssel, Zwischenspeicher,
  Chat bleiben); nichts wird wiederholt (429-Warteschlange der Anruf-Signale, Live-Kanal, Push-Verbindung, Widgets, Abgleich ruhen).
  Die App zeigt „Zweiter Faktor nötig“ mit „Im Browser einrichten“ (öffnet die Adresse des eigenen Servers mit `?user=`), „Erneut prüfen“
  und „Abmelden“; beim Zurückkehren in den Vordergrund wird `/app/resume` erneut versucht. Texte in de/en/es/ru/th.
- **Android: Chat-Schlüssel nach abgelehntem `/app/resume`** (2790): Wer sich danach mit demselben Konto am selben Server neu anmeldet,
  behält Chat-Schlüssel, Chat-Stand und ungesendete Antworten (der Server der bisherigen Anmeldung wird nicht mehr aus dem schon
  gelöschten Geräte-Schlüssel-Server gelesen, sondern notfalls aus der Server-Einstellung); anderes Konto trennt wie bisher.

- **Linux: Anklopf-Leiste blieb nach dem eigenen Gespräch stehen** (Bugs-DB 2384): Endete das eigene Gespräch, kurz
  nachdem ein zweiter Anruf als „Anklopfen“ ankam (vor der Antwort von `GET /api/calls/active`), blieb die Leiste ohne
  Klingeln stehen, bis zum nächsten Anlass oder Zeitablauf. Jetzt klingelt der Anruf dann normal mit der restlichen
  Klingeldauer.
- **Android: Anrufe in der Vorschau der Chat-Liste mit Ergebnis** (Bugs-DB 2382): Statt nur „Anruf“ bzw. „Verpasster
  Anruf“ steht dort derselbe Text wie am Eintrag im Chat (und wie im Web): „Verpasster Anruf (Nicht stören)“, „Anruf
  abgelehnt“, „Besetzt“, „Anruf – nicht angenommen“, „Anruf – keine Verbindung“, „Anruf · 1:05“ usw. Vorschauen, die
  vor dem Update gemerkt wurden, zeigen bis zum nächsten Öffnen des Chats weiter den kurzen Text.
- **iOS: eigener `If-None-Match` am URL-Zwischenspeicher vorbei** (Bugs-DB 2556): Schickt die App selbst einen ETag
  (derzeit nur die Tageszeile), fragt sie ohne lokalen Zwischenspeicher – sonst machte das System aus der 304 des Servers
  eine ältere gespeicherte Antwort eines anderen Stands (Pille bzw. Frage sprang nach `ai.today.changed` zurück).
  Andere Abrufe unverändert.
- **Plan-Karte und Rückmeldung im Ort „Saga“** (Bugs-DB 2515, iOS/iPadOS und Android): Wurde der Plan anderswo
  geändert, zeigt die Karte nach „Passt, los“ den neuen Plan mit „geändert – bitte neu freigeben“ statt still zu wechseln
  (`edited` vom Server, bei älteren Servern ab Plan-Fassung 2). Wurde er anderswo schon freigegeben, lädt die Karte den
  neuen Stand und „Passt, los“ ist aus (Android blieb der Knopf aktiv stehen). Beim (Wieder-)Verbinden und beim Zurückkehren
  in den Vordergrund holt die App den Stand gezeigter Aufträge einmal neu – ein verlorenes Live-Ereignis ließ sonst „Läuft“
  bzw. die Plan-Karte stehen. „Das wurde seitdem geändert.“ nach „Rückgängig“ bleibt auch nach Drehen bzw. Wechsel auf
  zwei Spalten (Android zeigte wieder „Rückgängig“); „Alte Fassung ansehen“ nur, wenn es eine gibt (bei Aufgaben nicht).
  Umrandete Knöpfe auf der KI-Karte („Ja, ohne Ideen“, „Rückgängig“; iOS auch „Ansehen“, „Ändern“, Rückfrage-Chips)
  mit sichtbarem Rand und goldener Schrift (WCAG AA, hell und dunkel; vorher Rand bzw. Fläche unter 3:1, Schrift 4,4:1).
  Android: Der Hinweis „Verlauf an/aus“ im Gespräch stimmt nach dem Umschalten in Einstellungen › Saga sofort.
- **Android: Absturz bei jeder KI-Antwort** (Bugs-DB 2506): Die KI-Darstellung nutzte das Regex-Kennzeichen `(?U)`, das Androids
  Regex-Engine (ICU) nicht kennt – „Frag deine Seiten“, Seiten-Hilfen und KI im Chat brachen auf echten Geräten ab. Jetzt feste
  Zeichenklassen wie auf dem Server (`ai_md.py`); Wächter-Test gegen `(?U)`/`UNICODE_CHARACTER_CLASS`, Unicode-Vektoren auf JVM
  und Gerät.

- **Eigener Sprechring überall gleich, schnellerer Messtakt** (Bugs-DB 2472, Entscheidung 26.11., iOS/iPadOS/Mac und
  Android): Spricht man selbst, bekommt die eigene Kachel den grünen Ring jetzt überall nach derselben Regel wie im Web
  (`Meeting.SelfRing`, gemeinsame Testvektoren `selfRing`): eigener Pegel über 0,03, 600 ms Nachlauf, stumm sofort aus;
  sichtbar wie alle Ringe nur ab drei Personen (2125). **Android** zeigte den eigenen Ring bisher nie (weder direkt noch
  über den Knoten). Gemessen wird der eigene Pegel nur, solange das eigene Bild eine Kachel ist (nicht schwebend) bzw.
  auf iOS während eines Knotenwechsels – im 1:1 über den Knoten nicht mehr jede halbe Sekunde (wie Web 2459). Die eigene
  Stimme bewegt die Bühne weiterhin nie. **Messtakt** einheitlich 500 ms (Web 330 ms): Android über den Knoten maß nur
  alle 3 s (Nachlauf 3,6 s, jetzt 600 ms), Android direkt alle 2 s, iOS direkt alle 1 s bzw. 2 s. Prüfung der
  Fingerabdrücke, Weg, Diagnose und Ton-Anzeige laufen im alten Takt weiter. Der Takt ist fest ab Anrufbeginn
  (Abstand 500 ms auch mit Messarbeit, sonst 550–700 ms und der Ring flackerte in Atempausen; `Meeting.tickDelay` bzw.
  `CallLogic.tickDelay`). **Akku:** Ist der Anrufbildschirm nicht zu sehen (App im Hintergrund, verkleinert,
  Bild-im-Bild), misst die App im alten Takt (direkt 2 s, Android über den Knoten 3 s) und den eigenen Pegel gar nicht;
  zurück vorn gilt ab dem nächsten Termin wieder der 500-ms-Takt. Tests: `MeetingTests` (iOS),
  `MeetingVectorsTest.selfRing`, `MeetingTickTest` (Android); Bilder: iOS `-hkHornPreview meet-trio-self`, Android `MeetShotsTest.eigenerRing2472`.
- **Sprechring: dritte Person sofort, stumm sofort aus** (Bugs-DB 2459, Nacharbeit zu 2125, iOS/iPadOS/Mac und
  Android): Im direkten Anruf (Mesh) zählte iOS die Personen für den Ring aus den Verbindungen – der Ring erschien erst,
  wenn die Verbindung zur dritten Person stand. Jetzt zählt wie im Web und auf Android die Teilnehmerliste (Verbindungen
  nur noch für ältere 1:1 ohne Liste). Stummschalten nimmt den Ring jetzt überall sofort weg, auch an der eigenen
  Kachel; der Nachlauf (600 ms) gilt nur noch für Sprechpausen – wie im Web. Android über den Knoten hielt den Ring
  nach dem Stummschalten bis zur nächsten Messung (bis ~3,6 s). Sprecher-Hysterese unverändert. Logik
  `Meeting.ringRoster`/`Meeting.audible`, Tests in `MeetingTests`.
- **Eigenes Logo im Lesezeichen-Dialog** (Bugs-DB 2460, iOS/iPadOS und Android): Beim Bearbeiten eines Lesezeichens
  mit eigenem Logo steht im Feld „Symbol“ nicht mehr der Pfad `/files/<id>`, sondern „Eigenes Logo“ mit kleiner
  Vorschau – gesperrt wie im Web. „Entfernen“ (Android: ×) gibt das Feld wieder frei (leer = automatisches Symbol).
  Unverändert gespeichert bleibt `icon` genau wie vorher. Hochladen und Ersetzen weiter nur im Web.
- **iOS/iPadOS: Sprechring leuchtet in Sprechpausen nicht mehr** (Bugs-DB 2457, Fund aus 2125, Anrufe über den Knoten): Kam
  in einem Takt von keinem Tonplatz ein Pegel (Sprechpause, Platz kurz ohne Rahmen, Gegenüber stumm), fiel die App auf
  den Sprecherplatz des Knotens zurück – der Ring blieb dort dauerhaft an. Der Rückfall gilt jetzt wie im Web nur,
  solange auf der Verbindung nie ein Pegel kam (Knoten ohne audio-level), und nie für eine stumme Person. Der eigene
  Pegel wird jeden Takt gemessen (vorher nur während eines Knotenwechsels, danach blieb der letzte Wert stehen); älter
  als 1,5 s zählt er nicht. Logik in `HornLogic.SpeakLevels`, Tests `HornSpeakTests` (mit Gegenprobe der alten Regel).
- **iOS/iPadOS: Leiste „Anruf läuft“ mit der Grenze des Knotens** (Bugs-DB 2418): Ein voller Knoten-Anruf zeigte „alle 4
  Plätze sind belegt“, obwohl 12 Geräte drin waren. Jetzt gilt im Knoten-Anruf die Grenze vom Server; Mesh und 1:1 bleiben
  bei 4/6.
- **Android: Knoten-Anruf behält die Grenze des Servers** (Bugs-DB 2418): Leiste „Gruppenanruf läuft / voll“,
  „Personen hinzufügen“ und der Text bei abgelehntem Beitritt kappten Anrufe über den Knoten auf die Mesh-Grenze 4
  (Ton 6) – „Personen hinzufügen“ war schon bei 5 Geräten voll. Jetzt gilt im Knoten-Anruf die Grenze vom Server
  (z. B. 12 mit Video); Mesh-Anrufe bleiben bei 4/6.
- **Android: stille Leiste nach Auflegen im Gruppenanruf** (Bugs-DB 2393): Spricht ein zweites eigenes Gerät im gerade
  hier beendeten Gruppenanruf weiter (ebenso 1:1 mit Begleitgerät bzw. nach der Übergabe), bietet die stille Leiste
  kein „Annehmen“ mehr an – sonst liefen zwei Gespräche. In der Ausnahme-Suche steht der Server einer föderierten Person
  nur noch einmal (Unterzeile), Kennungen mit IPv6-Host in eckigen Klammern (`~x@[2001:db8::1]`) sind wie am Server
  gültig.
- **Android: Personen anderer Server als Ausnahme bei „Nicht stören“** (Bugs-DB 2387): Die Suche unter Einstellungen ›
  Erreichbarkeit findet jetzt auch föderierte Personen (Kennung `~x@host`), eine gültige Kennung lässt sich wie im Web
  direkt eingeben. Nach dem Auflegen prüft die stille Leiste erneut, ob auf einem anderen eigenen Gerät noch ein
  Gespräch läuft, bevor sie „Annehmen“ anbietet. Die Anruf-Entscheidungen liegen in einer eigenen, getesteten Logik.

## [2.5.0] – 2026-11-24

> **Beta:** Saga ist im Alltag nutzbar, aber noch jung – mach regelmäßig Backups; einige Funktionen (vor allem Anrufe
> über Gjallarhorn) sind ausdrücklich experimentell.

Passt zu Saga-Server 2.5. **Die neuen Funktionen brauchen Saga-Server 2.5 und sind dort vorerst abschaltbar**
(Chat-Stufe 3, Gruppenanrufe über Knoten); mit älteren Servern und Gegenstellen bleibt alles wie bisher. Kurzfassung
(Englisch und Deutsch): [docs/release-notes/2.5.0.md](docs/release-notes/2.5.0.md).

### Kurzfassung

- **Anrufe über die Saga-Adresse hinter jedem Proxy** (Gjallarhorn, experimentell): iPhone/iPad, Android und die
  Mac-App tunneln ihre Anrufe per WebSocket über die normale Saga-Adresse; Personen in den laufenden Anruf holen und
  aus einem 1:1 eine Konferenz machen (iOS, Android).
- **Die Mac-App ist jetzt die Desktop-Hülle** um die Web-Oberfläche – mit Widgets, Teilen, Mitteilungen, Menüleiste,
  Spotlight und Selbst-Update. Die DMG von 2.5 einmal von Hand installieren, danach aktualisiert sie sich selbst.
- **Moderne Chats** auf iOS, Android und Linux: Gruppen mit Bild, Beschreibung und Admins, Anheften, Stummschalten mit
  Dauer, Erwähnungen, Formatierung, Kontakte.
- **Gemeinsam bearbeiten:** Zusammenführen statt Konfliktdialog (iOS, Android), live mitschreiben unter Linux.
- **Seiten und Datenbanken:** Unterseiten als Liste oder Galerie, Saga-Siegel, Titelbild- und Vorlagengalerie, Graph
  der Seiten, Widgets und Diagramme; BookOrbit „Lesen“ (iOS, Android).
- **Fehlerberichte und „Diagnose senden“** in allen Apps, Update-Hinweis unter „Info“; Härtung nach dem zweiten Pentest.

### Geändert – Linux: Release-Eintrag 2.5.0 in der AppStream-Metainfo (Bugs-DB 2242)

- GNOME Software zeigte als neueste Version noch die Notiz von 1.0.0. Die Metainfo nennt jetzt 2.5.0;
  `tools/set-version.sh` legt den Eintrag einer neuen Version künftig selbst an (`--check` verlangt ihn als neuesten),
  beim Release-Bau setzt `stamp-version.sh` den Bautag ein. Testversionen (RC) ersetzen den noch unveröffentlichten
  Eintrag durch ihren eigenen (sonst `releases-not-in-order` in `appstreamcli validate`).

### Behoben – Linux-Tests: Wackler im vollen pytest-Lauf (Bugs-DB 2239)

- Die Test-Fenster bleiben nach dem Test als Objekte leben; ihre dauerhaften Verbindungen an den Speicher liefen
  weiter. Nach ~50 Dateien kostete jeder Versionswechsel des Schein-Servers knapp 1 s Hauptschleife (Seitenleisten
  und Galerie-Proben von rund 240 alten Fenstern), unter Last riss so z. B.
  `test_locked_page_hides_database_block_actions` sein 5-s-Limit. Alte Fenster sind jetzt still (nur Testcode, die App hat ein Fenster).

### Geändert – Linux, Android: Testvektoren wie der Server (Bugs-DB 2240, 2241)

- `pm_schema.json` (Live mitschreiben) mit allen 284 Fällen des Servers, `chat_vectors.json` mit dem Abschnitt `image`
  (Linux prüft ihn jetzt mit: Bildnachricht, Vorschaubild, Datei-Kennungen; Android über `chat_image_vectors.json`).

### Behoben – iPhone/iPad: Aufgabe unter „Heute“ antippen öffnete den Editor nur kurz (Bugs-DB 2200)

- Unter „Heute“ (Seitenleiste und Ansicht „Heute“) erschien der Aufgaben- bzw. Termin-Editor beim Antippen mehrfach
  und schloss sich nach etwa einer Sekunde wieder: die Blätter hingen am Abschnitt, SwiftUI hängte sie dadurch an jede
  Zeile. Sie hängen jetzt einmal an der Liste; im übrigen App-Code hängt kein Blatt, Popover oder Foto-Auswahl mehr an
  einem Abschnitt (Logik-Prüfung).

### Behoben – iPhone/iPad: Feld „Verbindung“ im Anruf im hellen Modus unlesbar (Bugs-DB 2197)

- Das Feld „Verbindung“ (Weg zum Knoten) übernahm aus dem immer dunklen Anruf-Fenster weiße Schrift, das Popover selbst
  ist im hellen Modus aber hell. Sein Inhalt folgt jetzt dem Farbschema des Systems (wie Teilnehmerliste und
  Runensiegel) – hell und dunkel lesbar, auch bei großer Schrift.

### Behoben – iPhone/iPad: „Gruppenbild wählen …“ schloss die Gruppeninfo (Bugs-DB 2199)

- In der Gruppeninfo einer eigenen Gruppe schloss „Gruppenbild wählen …“ bzw. „Neues Bild wählen …“ das ganze Blatt,
  statt die Fotoauswahl zu zeigen: die Auswahl hing am Abschnitt „Beschreibung“, SwiftUI hängte sie dadurch an jede
  Zeile (vier Fotoauswahlen auf einen Tipp). Auswahl und Hochladen hängen jetzt einmal am Blatt.

### Behoben – Mac: nach der Übernahme iPhone → Mac kein Ton (Bugs-DB 2198)

- Die Desktop-Hülle meldet die Fähigkeit `mic`: schickt das Web `mic.active` (beim Einschalten bzw. wenn die Aufnahme
  stumm hängt), gibt sie eine von WebKit stummgeschaltete Aufnahme nativ frei (`setMicrophoneCaptureState(.active)`,
  nur aus „stumm“) – die Übernahme hat so auch ohne Klick Ton. Braucht den Web-Teil aus Saga-Server 2.5 (`static/calls.js`).

### Behoben – Android: Anruf-Fähigkeiten gleich nach Koppeln bzw. Start melden (Bugs-DB 2194)

- Die Android-App meldete ihre Anruf-Fähigkeiten (`PUT /api/calls/caps`) erst beim ersten Anruf, beim Öffnen eines
  Chats oder der Einstellungen – der erste 1:1 an ein frisch gekoppeltes Android-Gerät lief deshalb direkt statt über
  den Knoten („Gegenstelle veraltet“). Jetzt meldet sie, sobald die Chat-Schlüssel bereit sind, und auch beim ersten
  Verbinden des Live-Kanals. iOS und Linux meldeten schon früh; der Server 2.5 behandelt frische Geräte zusätzlich
  als aktuelle App.

### Behoben – iPhone/iPad: Feld „Verbindung“ im Anruf bei sehr großer Schrift abgeschnitten (Bugs-DB 2191)

- Bei den Bedienungshilfen-Größen rollt das Feld „Verbindung“ (Weg zum Knoten), wenn es nicht auf den Bildschirm
  passt; Knoten, Weg, RTT und Empfangsqualität stehen untereinander statt in zwei Spalten, die Marke „Experimentell“
  steht unter dem Titel, und der Hinweis-Satz wird mit der Schrift breiter statt fest 250 pt. Bei Standardschrift
  unverändert.

### Behoben – iOS/iPadOS: Bildschirm, den jemand mitten im Knoten-Anruf teilt, wurde nicht gezeigt (Bugs-DB 2193)

- Begann jemand zu teilen, während die App schon im Anruf über den Knoten war, blieb die Kamera zu sehen – das Bild kam
  an und wurde dekodiert, aber die Anrufansicht zeichnete nicht neu (sie beobachtet nur den Anruf, nicht die
  Knoten-Sitzung). Jetzt meldet die Knoten-Sitzung jede Änderung von Bildschirm, Kamerabildern und Zustand
  (Mikrofon/Kamera/Teilen) an die Ansicht – wie Android. Dasselbe behebt das nach „Teilen beenden“ einige Sekunden
  eingefrorene Bildschirmbild und Kacheln, die ein später ankommendes Kamerabild nicht zeigten.
- Klingeln einer Gruppe ohne eigenen Namen: die anrufende Person stand doppelt da („Anna · Anna, Ben“) – jetzt nur die
  Liste der Mitglieder.

### Geändert – Alle Apps: Gjallarhorn als „Experimentell“ gekennzeichnet

- Anrufe über den Anruf-Knoten sind in 2.5 experimentell – ruhig gekennzeichnet, ohne Warnung bei jedem Anruf:
  kleine Marke „Experimentell“ an der Verbindungs-Info (iOS/iPadOS: Feld „Verbindung“; Android: „Verbindungsdetails“)
  und an der Teilnehmerliste, dazu ein Satz in der Verbindungs-Info: getestet mit bis zu 4 Personen bzw. Geräten je
  Anruf, Probleme über „Diagnose senden“ melden. Linux (Anrufe laufen im Browser): eine Zeile unter Einstellungen →
  Info → Hilfe. Mac: die Hülle zeigt die Web-Oberfläche, die Kennzeichnung kommt vom Server. Texte in allen fünf Sprachen.

### Geändert – iOS und Android: Meeting-Ansicht rechnet wie das Web (Bugs-DB 2161)

- Eine Wahrheit: iOS und Android lesen die Meeting-Vektoren des Servers (`tests/meeting_vectors.json`) unverändert und
  ohne Ausnahmelisten; alle Fälle sind auf beiden Plattformen grün.
- Eigenes Bild: Größe auf allen Plattformen gleich gerechnet – Breite nach der Ausrichtung der Kamera (quer 22 %,
  120–280; hochkant 26 %, 90–160), Faktor S/M/L, bei wenig Höhe bis zur Hälfte kleiner. Im Sprecher-Layout mit
  höchstens zwei Personen schwebt es (bisher Kachel im Streifen).
- Galerie: gewählt im 1:1 ohne Teilen gibt es die Galerie mit zwei Kacheln (bisher 1:1); geteilte Bildschirme stehen
  vor den Video-Kacheln (iOS sortierte sie zwischen die Personen); Android: eine Kachel nimmt die volle Breite.
- „Kacheln ohne Video zeigen“ aus: wer in den letzten 5 s gesprochen hat, bleibt sichtbar – jetzt auch außerhalb der
  Galerie (iOS bisher nur in der Galerie und nur während des Sprechens); Hinweis „+ n ohne Video“ in allen Layouts.
- Android: Streifen in der Präsentation bis 1440 dp 160 breit (bisher 200).
- Tests: `MeetingTests.swift` (auch `selfPipSize`), `MeetingVectorsTest.kt` ohne Abweichungen; neue Bilder-Beispiele
  `-hkHornPreview meet-gallery2|speaker2|gallery-screen|novideo-speaker`.

### Behoben – iPhone/iPad: Widgets in Seiten aktualisierten sich nicht in der offenen Seite (Bugs-DB 2186)

- Wetter, Lesen, Kennzahlen, Gewohnheiten, Anstehendes und Diagramme holten ihre Werte nur beim Öffnen, wenn sich die
  Seite selbst änderte, und beim Zurückkehren in die App. **Ziehen zum Neuladen** holt sie jetzt immer neu, und wie im
  Web laden sie nach, sobald sich Einträge ihrer Quell-Datenbank ändern – auch auf anderen Geräten (Live, ohne
  ständiges Abfragen).

### Behoben – iPhone/iPad: Widgets auf dem Home-Bildschirm blieben auf altem Stand (Bugs-DB 2185)

- Das Widget **Seite oder Datenbank** holte bisher alle Einträge der Datenbank und filterte selbst – bei großen
  Datenbanken zu viel für das Widget, WidgetKit zeigte dann stumm den alten Stand (auch die Seiten-Karte daneben). Jetzt
  rechnet der Server Ansicht, Filter und Sortierung und schickt nur die ersten Einträge samt Anzahl (ältere Server wie
  bisher). Titelbild und Symbol der Seiten-Karte kommen immer frisch (vorher bis zu einer Stunde aus dem Zwischenspeicher).
- Alle Widgets laden alle 15 Minuten neu (vorher 30 Minuten bzw. 2 Stunden) und wie bisher sofort, wenn die App in
  den Hintergrund geht. Klappt ein Abruf nicht oder lädt das System länger nicht nach, zeigen sie den letzten Stand mit
  **„Stand: 14:05“** statt stumm alter Daten.

### Behoben – iOS: Mitteilung antippen öffnete Saga nicht am Ziel (Bugs-DB 2187)

- Lag Saga im Hintergrund, beendete das Antippen einer Mitteilung die App sofort – die Mitteilung verschwand, Chat
  bzw. Seite gingen nie auf. Ursache war die Rückmeldung an das System auf einem Hintergrund-Faden, die iOS mit einem
  Absturz quittiert. Antippen öffnet jetzt immer den Chat, die Seite (mit Kommentar bzw. Block) oder – neu – bei der
  Erinnerung an fällige Aufgaben die Aufgaben, aus dem Hintergrund, im Vordergrund und beim Kaltstart. Anruf-Mitteilungen
  unverändert; die Mac-Hülle meldet ebenso auf dem Haupt-Faden zurück.

### Behoben – Linux: App fror beim Stoppen des Klingeltons ohne Tondienst ein (Bugs-DB 2175)

- Lief weder PulseAudio noch PipeWire, konnte das Stoppen des Klingeltons die App dauerhaft einfrieren: GStreamer
  öffnete die Tonausgabe über pipewire-alsa, und das blieb ohne laufendes PipeWire hängen. Ohne Tondienst bleibt der
  Klingelton jetzt still (Leiste und Mitteilung wie bisher), die Ausgabe geht direkt an PulseAudio bzw. PipeWire, und
  Starten und Stoppen laufen in einem eigenen Faden – die Oberfläche wartet nie darauf.

### Behoben – Linux, Live mitschreiben: fremde Schreibmarke bleibt nicht an einem Zufallsbuchstaben hängen (Bugs-DB 2183)

- `linux/hlidskjalf/collabmodel.py` wieder gleich dem Server (testing 7d8fb42, Bugs-DB 2180): kurze gleiche Inseln (unter
  3 Zeichen) zwischen zwei Ersetzungen werden mit ersetzt („world“ → „there“ behält nicht das „r“). Ersetzt man in der
  Linux-App Text, während jemand anderes die Schreibmarke darin hat, steht sie danach hinter dem neuen Text.

### Behoben – Linux, Live mitschreiben: ersetzter Text mischte sich mit gleichzeitigem Tippen (Bugs-DB 2178)

- Ersetzte die App den Text eines Blocks oder den Titel, während jemand anderes am Ende des alten Textes weitertippte,
  konnte das Getippte je nach Gerät mitten im neuen Text landen („Start fre|r f|md“). Das Dokumentmodell fügt jetzt
  wie der Server (2.5) erst den neuen Text ein und löscht danach den alten; das Getippte steht dahinter.

### Behoben – Linux: Blockmenü „Farbe“ öffnete gleich die Textfarben

- Im Blockmenü sprang **Farbe** direkt in die Liste der Textfarben; **Standard** (Farbe entfernen) und **Hintergrund**
  waren so nicht erreichbar. Ursache: Untermenüs in einem Untermenü bekamen denselben internen Namen. Jetzt öffnet
  „Farbe“ wieder die Auswahl Standard / Textfarbe / Hintergrund.

### Behoben – Linux: graue Tabellenzellen im hellen Modus ohne Farbe

- Tabellenzeilen, -spalten und -zellen mit der Farbe **Grau** hatten im hellen Modus keinen Hintergrund: ein Kommentar
  in `style.css` endete vorzeitig, GTK verwarf die Regel danach („Expected a valid selector“). Die übrigen Farben und
  der dunkle Modus waren nicht betroffen.

### Behoben – Linux: Absturz beim Schließen von Seiten mit dem Widget „Unterseiten“ (Fedora 45)

- Unter Python 3.15 (Fedora 45) konnte die App mit einem Speicherzugriffsfehler abstürzen, wenn Pythons
  Speicherbereinigung die Karten des Widgets „Unterseiten“ einer nicht mehr angezeigten Seite abräumte (in den
  Linux-Tests reproduzierbar). Die Karten hängen ihre Aufräumfunktion jetzt so an, dass die Speicherbereinigung sie
  nicht vorher leeren kann.

### Geändert – iOS, Anrufe: Bildschirm eines anderen eigenen Geräts als Präsentation (Bugs-DB 2160)

- Teilt ein **anderes eigenes Gerät** den Bildschirm, zeigt die Meeting-Ansicht ihn als Bildschirmkachel mit Gerätename
  („Bildschirm von Max (iPad)“, Auto → Präsentation) – in beiden Richtungen (Begleitgerät teilt → Hauptgerät zeigt ihn,
  Hauptgerät teilt → Begleitgerät zeigt ihn), im Mesh wie über den Knoten. Unverändert: den Bildschirm dieses Geräts zeigt
  es nie, eigene Begleitgeräte bekommen keine Personen- oder Kamerakachel, das eigene Hauptgerät erscheint auf dem
  Begleitgerät nicht als Person (MEETING-SPEC §4.2, wie Web).
- Die gemeinsamen Testvektoren des Servers (`tests/meeting_vectors.json`) liegen jetzt unverändert als
  `ios/Tests/vectors/meeting.json` und werden vollständig geprüft; die bisherigen iOS-Fälle stehen in
  `ios/Tests/vectors/meeting_app.json`. Dabei an das Web angeglichen: Bildschirmkacheln in Startreihenfolge (die neueste
  auf der Bühne, im Streifen vorn), zweite Kamera-Kachel direkt hinter der Person, Galerie mit einer Kachel einspaltig,
  Streifen unter 1100 pt und in der Präsentation bis 1440 pt schmal (160 pt).

### Neu – iOS: Saga-Siegel als Seitensymbol

- Seiten mit einem **Saga-Siegel** (`/siegel/<farbe>/<motiv>.svg`, 36 Motive in Weinrot, Smaragd, Elfenbein) zeigen es
  jetzt überall als Bild – Seitenkopf, Seitenbaum, Suche, Verweise, Datenbank-Zeilen, Verschieben, Unterseiten-Block,
  @-Liste im Editor und das Widget „Seitenkarte“ – statt den Pfad als Text. Geladen wird wie bei eigenen Bildern mit
  `?w=`, der Server liefert dann PNG. Chat-Verweise auf Seiten mit Bild-Symbol zeigen das Standardsymbol statt des Pfads.
- Die Symbol-Auswahl hat einen Bereich **Saga-Siegel**: Farbe wählen (gemerkt; bei einem Siegel dessen Farbe) und ein
  Motiv antippen – Namen vom Server in der App-Sprache, VoiceOver „Siegel Rabe (Weinrot)“, Raster wächst mit der Schrift.
  Nur mit Server-Fähigkeit `siegel1` (bei Seiten anderer Instanzen auch deren Server); ältere Server: wie bisher.

### Behoben – iOS: „Anruf voll“ verständlich, kein doppelter Verweis bei „/Seite“

- Ist ein Gruppenanruf voll, zeigt die App den Text des Servers bzw. wie im Web „Der Anruf ist voll – alle {n} Plätze
  sind belegt (jedes Gerät zählt, auch ein zweites zum Teilen) …“ statt „höchstens n Geräte“; in der Leiste „Anruf läuft“
  mit eigenem Gerät im Anruf den Hinweis, dass „Hierher übernehmen“ trotzdem geht. „Klingeln“/„Erneut klingeln“ sind bei
  vollem Anruf gesperrt, „Alle erneut klingeln“ fehlt (Bugs-DB 2154).
- „/Seite“ und „/Datenbank“ im Editor legen mit `"link": false` an: der Server hängt keinen zweiten Verweis mehr ans
  Ende der Seite (Bug 2151).

### Neu – Android: Saga-Siegel als Seitensymbol

- Seiten mit einem **Saga-Siegel** (`/siegel/<farbe>/<motiv>.svg`, 36 Motive in Weinrot, Smaragd, Elfenbein) zeigen das
  Siegel als Bild – im Seitenkopf, im Seitenbaum, in Suche, „Verlinkt von“, Unterseiten-Block, Datenbank-Zeilen, Heute
  und in der Seiten-Auswahl im Chat. Die App lädt es wie eigene Bilder mit `?w=` (64/128/256 px, PNG vom Server); bei
  Seiten anderer Saga-Instanzen vom eigenen Server (dieselben Dateien). Bisher stand dort der Pfad als Text.
- Symbol-Dialog: neben „Emoji“ der Bereich **Saga-Siegel** – Farbwahl (zuletzt gewählte Farbe bleibt, ein gesetztes
  Siegel bringt seine Farbe mit) und Raster der Motive, Namen in der App-Sprache (`GET /api/siegel`). TalkBack liest
  „Siegel Rabe (Weinrot)“ und markiert das jetzige Symbol; im Seitenkopf „Seitensymbol: Siegel Rabe (Weinrot)“.
  Nur mit Server-Feature `siegel1` (Seiten anderer Server: deren `remote.caps` `siegel1`), sonst wie bisher.
- Pfade erscheinen nirgends mehr als Text (Seitenverweis über „/Seite“, Aufgabenquellen, Widget „Heute“, Sicherung,
  Vorlagengalerie); unbekannte Pfade zeigen das Standardsymbol.

### Behoben – Android: voller Anruf verständlich (Bugs-DB 2154), „/Seite“ ohne doppelten Verweis, Anruf-Hinweise

- Ist ein Anruf voll, zeigt die App den Text des Servers bzw. „Der Anruf ist voll – alle n Plätze sind belegt (jedes
  Gerät zählt, auch ein zweites zum Teilen) …“, für ein weiteres eigenes Gerät „… „Hierher übernehmen“ geht trotzdem.“
  Bisher „Der Anruf ist voll (Gerätegrenze: n)“. Unter „Nicht dabei“ sind Klingeln und Erneut klingeln bei vollem
  Anruf gesperrt (wie im Web), mit Hinweis.
- „/Seite“ und „/Datenbank“ im Editor schicken `"link": false` – der Server hängt seit 2.5 sonst einen zweiten Verweis
  ans Ende der Elternseite.
- Der Hinweis „Verbindung wird neu aufgebaut“ nach einem Netzwechsel blieb stehen, wenn gar kein Neuaufbau begann;
  Änderungen am Seitenkopf aus dem Web werden 250 ms gesammelt (wie iOS) statt je Ereignis abgefragt.

### Geändert – Android: Bildschirm eines anderen eigenen Geräts als Präsentation (§4.2, Bugs-DB 2160)

- Teilt ein **anderes eigenes Gerät** den Bildschirm, erscheint er jetzt als Bildschirmkachel mit Gerätename („Erik
  (Tablet)“, Auto → Präsentation) – in beiden Richtungen: auf dem Hauptgerät der Bildschirm des Begleitgeräts, auf dem
  Begleitgerät der des Hauptgeräts; im Mesh wie über den Knoten. Eigene Geräte erscheinen weiterhin nie als Personen-
  oder Kamerakachel, den Bildschirm dieses Geräts zeigt die App nie (eigene Freigabe: rote Leiste). Bisher fehlte der
  Bildschirm eigener Geräte ganz.
- Tests lesen jetzt die gemeinsamen Meeting-Vektoren des Servers unverändert (`meeting_vectors.json`, bisher eine
  eigene Android-Fassung); Kachel-Kennungen wie Web/iOS (`wer|gerät:scr`). Wo die App bewusst anders rechnet (Raster
  mit einer Kachel, Streifenbreite 1100–1440 dp in der Präsentation, Größe des eigenen Bilds, Sprecher-Ansicht allein),
  benennt der Test die Abweichung mit dem App-Wert. Sichtbar unverändert: das eigene Bild schwebt nur im 1:1.

### Neu – Linux: Saga-Siegel als Seitensymbol

- Seitensymbole `/siegel/<farbe>/<motiv>.svg` (36 Motive in Weinrot, Smaragd, Elfenbein) erscheinen als Bild statt
  als Pfad: Seitenkopf, Seitenbaum, Favoriten/Zuletzt, Suche, Datenbank-Zeilen, Unterseiten-Widget, Seitenauswahl im
  Chat. Geladen wird immer das PNG des Servers (`?w=64|128|256`), nie das SVG; auch für Seiten anderer Instanzen
  vom eigenen Server. Andere Pfade (z. B. ein von älteren Servern gekürztes „/siegel/“) zeigen das Ersatzsymbol.
- Symbol-Dialog: zweiter Bereich **Saga-Siegel** (Umschalter Emoji | Saga-Siegel) mit Farbwahl, Suche nach Namen und
  Raster der Motive (Namen aus `GET /api/siegel` in der Sprache der App, Screenreader „Siegel Rabe (Weinrot)“,
  aktuelles Siegel markiert, zuletzt gewählte Farbe gemerkt). Nur wenn der Server `siegel1` meldet – bei Seiten
  anderer Instanzen auch deren Server.

### Behoben – Linux: „Anruf voll“ verständlich, „/Seite“ ohne doppelten Verweis

- Leiste „Anruf läuft“ bei vollem Anruf: Text des Servers, sonst wie im Web „alle {n} Plätze sind belegt (jedes Gerät
  zählt, auch ein zweites zum Teilen)“; mit eigenem Gerät im Anruf der Hinweis, dass „Hierher übernehmen“ trotzdem
  geht (Bugs-DB 2154).
- „/Seite“ und „/Datenbank“ im Editor legen die Seite mit `"link": false` an – der Server hängt seit Bug 2151 sonst
  selbst einen zweiten Verweis an.

### Neu – Linux: Titelbild-Galerie

- Das Titelbild-Menü („Ändern“) und „Titelbild hinzufügen“ bieten wie Web, iOS und Android **Galerie …** und
  **Zufällig** (nie das jetzige Bild) an, dazu **Über dieses Bild** bei Galerie-Bildern (Titel, Künstler, Datum,
  Nachweis, „Zur Quelle ↗“; ausgeblendete Bilder: Hinweis „nicht mehr zur Auswahl“).
- Dialog „Titelbild-Galerie“: „Zufällig“ oben, je Gruppe ein Abschnitt mit Vorschaubildern (Ausschnitt nach der
  empfohlenen Position), Screenreader-Name „Titel – Künstler, Datum“, Herkunftshinweis unten. Die Auswahl setzt Bild
  und empfohlene Position.
- Seiten anderer Saga-Instanzen: nur mitgelieferte Bilder; gesperrte Seiten: keine Galerie. Ältere Server ohne
  `GET /api/covers` (404/403): Menü wie bisher.

### Behoben – iOS, Android: Symbol, Titelbild und Sperre aus Web/anderem Gerät kommen live an

- Die offene Seite übernimmt Änderungen am Seitenkopf aus dem Web oder von einem anderen Gerät sofort und still:
  Symbol, Titelbild samt Position, Sperre, Eigenschaften (Datenbank-Eintrag), Schrift. Bisher kamen nur Änderungen an
  Inhalt und Titel an (Server-Ereignis `note.changed` mit `meta: true` wurde übergangen). Eigene Eingaben und ein
  gerade hochgeladenes Titelbild bleiben unberührt; ohne Live-Kanal hilft die Anwesenheitsmeldung (alle ~20 s).
- Wird die Seite anderswo gesperrt, erscheint sofort das Schloss und Bearbeiten endet. Kommt die Sperre erst beim
  Speichern an (423), zeigen beide Apps sie gleich und behalten die Eingaben als Entwurf; nach dem Entsperren (hier
  oder anderswo) wird nachgespeichert.
- Ein fremder Titel überschreibt das Titelfeld nicht, solange man darin steht – er folgt beim Verlassen, sofern
  man nichts getippt hat.
- Karten in Galerie/Board laden nach, wenn sich Titelbild, Symbol oder Sperre eines Eintrags ändern.

### Behoben – iOS, Android: Anruf endete nach Netzwechsel trotz laufender Verbindung

- iOS: Ein ICE-Neuaufbau, während die Verbindung bestehen bleibt (z. B. nach kurzem Netz- oder Server-Aussetzer),
  gilt als erledigt, sobald die Gegenstelle geantwortet hat und die Verbindung steht. Bisher endete der Anruf nach
  drei Versuchen (rund 60 s) mit einer Verbindungs-Fehlermeldung, obwohl Ton und Bild liefen.
- Android: derselbe Fall beendete den Anruf nicht, aber der Hinweis „Verbindung wird neu aufgebaut“ blieb stehen und
  ein späterer echter Abbruch bekam keinen neuen Versuch mehr.
- iOS, Android: Person eines anderen Servers im Seiten-Chat hinzugefügt – der Hinweis sagt jetzt wie im Web, dass sie
  danach unter „Nicht dabei“ klingeln gelassen wird (es klingelt dann nicht von selbst).

### Geändert – Linux: 1:1 über Knoten (Grundsatz Y) klingelt wie ein Anruf zu zweit

- Die Linux-App meldet die Fähigkeit `horn_ring` (klingelt bei Anrufen über Knoten, das Gespräch läuft im Browser).
  Saga-Server 2.5 zählt sie damit als fähig: Anrufe zu zweit an Linux-Nutzer laufen über den Knoten statt direkt mit
  dem falschen Hinweis „Gegenstelle veraltet“, und reine Linux-Nutzer werden zu Gruppenanrufen über Knoten eingeladen.
- Ein 1:1 über Knoten zeigt Leiste und Mitteilung wie ein Anruf zu zweit („Anruf von …“, „Ablehnen“/„Annehmen“, nicht
  „Gruppenanruf“), „Annehmen“ öffnet `#call-<id>-<audio|video>` im Browser (die Web-Oberfläche tritt dem Raum dort bei).
  Wird auf einem anderen Gerät angenommen, hört das Klingeln sofort auf. Ältere Server: alles wie bisher.

### Neu – iOS: Personen im laufenden Anruf hinzufügen und 1:1 → Konferenz (L8/L9)

- Teilnehmerliste mit Knopf „Person hinzufügen“ (nur mit Server-Feature `call_add` und `can_add`): Auswahl aus den
  Kontakten bzw. der Personensuche wie in der Gruppeninfo, wer im Anruf ist, fehlt, Mitglieder ohne Gerät „im Chat –
  klingelt erneut“; `POST /api/calls/{id}/add`. Seiten-Chat: Rückfrage „Seite teilen?“ (409 `page_confirm`) und dann
  „Teilen und anrufen“. Hinweise für voll, Rechte, entfernt, andere Server (Zustimmung ausstehend), Nachrichtenanfrage
  und „zu oft“; danach geht der Gruppenname für die Neuen erneut verschlüsselt raus (wie in der Gruppeninfo).
- Im 1:1 über einen Knoten (Feature `call_move`) zieht derselbe Knopf in eine neue Gruppe um: Antwort `moved`/`call`
  bzw. Ereignis `call.move` (auch verpasst, bei der nächsten Abfrage) – der Anruf läuft **ohne Neuaufbau** als
  Gruppenanruf weiter (Titel, CallKit-Name, „Nicht dabei“, „Person hinzufügen“); ist das alte 1:1 offen, öffnet sich die
  neue Gruppe. Direktes und föderiertes 1:1: der Knopf zeigt nur den Hinweis des Servers. Chat-Eintrag im alten 1:1
  „In Gruppenanruf verschoben · 0:42“ mit „Zur Gruppe“. Ältere Server ohne die Features: unverändert.

### Neu – iOS/Android: Anrufe über die Saga-Adresse hinter jedem Proxy (Tunnel, A3)

- Gruppenanrufe über den eingebauten Knoten gehen jetzt auch, wenn Saga hinter einem Proxy läuft, der TLS selbst beendet
  (z. B. Nginx Proxy Manager mit „Websockets Support“): je Leitung ein WebSocket an `wss://<Saga>/api/sfu/ws`
  (`saga-tunnel.1`), darin ICE-TCP; Echo-Unterdrückung, Jitter-Puffer, Ratenregelung und Ende-zu-Ende-Verschlüsselung
  bleiben unverändert. Der WebSocket steht schon, bevor die Antwort gesetzt wird (kein langsamerer Aufbau), der lokale
  Port gilt nur für 127.0.0.1 und nur für die erste Verbindung.
- Wegwahl: Bietet der Server nur den Tunnel an, laufen UDP (falls angeboten) und Tunnel gleichzeitig, ohne Warten auf
  ICE-TCP/TLS; sonst bleibt die Reihenfolge UDP → TCP → TLS, der Tunnel kommt zuletzt. Weg-Anzeige „WebSocket über die
  Saga-Adresse“, Diagnose-Weg `ws`; reicht der Proxy keinen WebSocket durch, steht in Diagnose und Fehlerprotokoll
  „Proxy reicht WebSocket nicht durch“. Ältere Server ohne Tunnel: alles wie bisher.

### Neu – Mac (Desktop-App): telefoniert auch hinter Nginx Proxy Manager (Tunnel, A3)

- Die Anrufseite in der Desktop-App nimmt denselben Tunnel wie die iOS-App: Die Hülle meldet die Fähigkeit `tunnel` und
  öffnet über die Brücke `hkTunnel` je Leitung den WebSocket zum Knoten und einen lokalen Port (nur 127.0.0.1, nur die
  erste Verbindung, erst kurz vor dem Setzen der Antwort); das Web biegt den ICE-TCP-Kandidaten darauf. Nur für die
  eigene Saga-Adresse, alle Tunnel zu bei Seitenwechsel, Neuladen und Abmelden. Neues Entitlement
  `com.apple.security.network.server` (Lauscher in der Sandbox). Braucht Saga-Server 2.5 mit dieser Fähigkeit; ältere
  Server und Browser ohne Hülle: alles wie bisher.

### Neu – Android: Person im Anruf hinzufügen, 1:1 wird zur Konferenz

- **Gruppenanruf:** In der Teilnehmerliste (und unter „Mehr“) steht **„Person hinzufügen“**, wenn man im Chat Personen
  hinzufügen darf. Die Auswahl zeigt ohne Eingabe die Kontakte, mit Eingabe die Personensuche; wer schon im Anruf ist,
  fehlt, Mitglieder ohne Gerät im Anruf stehen als „im Chat – klingelt erneut“ da. Mitglieder klingeln, andere werden
  Mitglied des Chats und klingeln dann. Im Seiten-Chat fragt die App vorher „Seite teilen?“ („Teilen und anrufen“).
  Hinweise bei vollem Anruf, fehlenden Rechten, wartender Bestätigung eines anderen Servers bzw. offener Einladung und
  bei zu häufigem Klingeln; danach geht der Gruppenname auch an die Neuen.
- **1:1 über einen Anruf-Knoten:** „Person hinzufügen“ legt eine neue Gruppe mit euch beiden und den Hinzugefügten an –
  der Anruf läuft **ohne Neuaufbau** weiter und ist danach ein Gruppenanruf: Titel der Gruppe im Anruf, in der
  Mitteilung und in der Systemanzeige (Telecom), Teilnehmerliste mit „Nicht dabei“, die Anruf-Knöpfe der neuen Gruppe
  führen zum Anruf zurück; ist das alte 1:1 offen, öffnet sich die Gruppe. Das gilt auch für das Gegenüber und ohne
  Live-Ereignis (die Abfrage erkennt den neuen Chat). Im alten 1:1 steht „In Gruppenanruf verschoben · m:ss“ mit
  **„Zur Gruppe“**. Direkter bzw. föderierter 1:1: der Knopf erklärt, warum es dort nicht geht.
- Braucht Saga-Server 2.5 mit `call_add` bzw. `call_move`; ältere Server: alles wie bisher.

### Neu – Android: Gruppenanruf „Nicht dabei“ mit „Erneut klingeln“

- Die Teilnehmerliste eines Gruppenanrufs (direkt und über Knoten) zeigt unter den Teilnehmenden den Abschnitt **„Nicht
  dabei“**: Chat-Mitglieder ohne Gerät im Anruf mit Profilbild, Name und Zustand („klingelt …“, „hat abgelehnt“, „nicht
  angenommen“, „hat den Anruf verlassen“, „noch nicht eingeladen“, „entfernt“, „App zu alt“). Je Person **„Erneut
  klingeln“** bzw. „Klingeln“, oben **„Alle erneut klingeln“**; Entfernte darf nur der Gastgeber erneut klingeln lassen.
  Ein Tippen zeigt sofort „klingelt …“; geht es schief, steht der alte Zustand wieder da mit Hinweis (z. B. „Gerade zu
  oft geklingelt – bitte etwa eine Minute warten.“). „klingelt …“ läuft nach der Klingeldauer von selbst ab.
- Wer erneut angeklingelt wird, hört es wieder klingeln – auch wenn das erste Klingeln auf dem Gerät schon vorbei oder
  abgelehnt war; die Klingeldauer zählt ab dem erneuten Klingeln. Ältere Server zeigen den Abschnitt nicht.

### Neu – iOS: Gruppenanruf „Nicht dabei“ und Erneut klingeln

- Die Teilnehmerliste eines Gruppenanrufs (direkt und über Knoten, iPhone und iPad) zeigt unter den Teilnehmenden den
  Abschnitt **„Nicht dabei“**: Chat-Mitglieder ohne Gerät im Anruf mit Profilbild, Zustand („klingelt …“, „hat
  abgelehnt“, „nicht angenommen“, „hat den Anruf verlassen“, „noch nicht eingeladen“, „entfernt“, „App zu alt“) und
  Knopf **„Erneut klingeln“** bzw. „Klingeln“; „Alle erneut klingeln“ ab zwei Personen. Entfernte Personen lässt nur
  der Gastgeber erneut klingeln. Ein Tipp zeigt sofort „klingelt …“; geht es nicht (zu oft, keine Berechtigung), steht
  der Grund im Abschnitt. Allein im Anruf erreicht man die Liste über „Nicht dabei (n)“. Braucht Saga-Server 2.5 (L7).
- Wer erneut geklingelt wird, hört es jetzt auch, wenn der Anruf auf dem Gerät schon abgelehnt, verpasst oder verlassen
  war – das Klingeln zählt ab dem letzten Klingeln (`invite_since`), nicht ab dem Beginn des Anrufs.

### Neu – iOS: Unterseiten als Liste oder Galerie

- Der Block „Unterseiten“ (Server 2.5, `subpages1`) erscheint auf iPhone und iPad nativ statt als Hinweis „neuere Version
  nötig“: als **Galerie** (Karten mit Bild im Hochformat 2:3 bzw. als Banner 16:9, darunter Symbol und Titel; iPhone
  hochkant zwei Spalten, iPad je nach Kartengröße mehr) oder als **Liste**. Tippen öffnet die Seite bzw. Datenbank, auch
  bei Seiten anderer Saga-Instanzen. Ohne Bild zeigt die Karte das Seitensymbol; „und n weitere“ ab 200 Unterseiten.
- Leerer Block: Hinweis und – wer hier anlegen darf – „Unterseite anlegen“. Die Liste lädt neu, wenn die Seite wieder
  sichtbar wird oder sich ihre Unterseiten ändern. Einrichten (Ansicht, Kartenbild, Größe) bleibt im Web.

### Neu – Android: Unterseiten als Liste oder Galerie (Widget „Unterseiten“)

- Der Block „Unterseiten“ (Server 2.5, `subpages1`) erscheint in der Seite nativ statt als Ersatzkarte: als **Liste** (Symbol
  und Titel) oder als **Galerie** mit Karten – Bild im Hochformat (erstes Bild der Seite, z. B. Buchcover), als Titelbild
  16:9 oder ohne Bildfläche. Handy hochkant zwei Spalten, Tablet mehr; fehlt ein Bild, steht das Seitensymbol groß auf
  ruhiger Fläche. Tippen öffnet die Unterseite (auch Datenbanken und Seiten anderer Server), „+ n weitere“ und der
  Leerzustand mit „Unterseite anlegen“ sind dabei. Einrichten bleibt dem Web vorbehalten.
- Widget-Werte einer Seite sind beim Zurückkehren sofort wieder da und werden dann aufgefrischt; ohne Netz bleibt der
  letzte Stand stehen.

### Neu – Linux: Widget „Unterseiten“ als Liste oder Galerie (`subpages1`)

- Die Linux-App zeigt die neue Widget-Art statt der Ersatzkarte: als **Galerie** (umbrechendes Kartenraster, Bild im
  Hochformat 2:3, als Titelbild 16:9 oder ohne Bild, darunter Symbol und Titel) oder als **Liste**. Klick oder Eingabetaste
  öffnet die Unterseite – auch Datenbanken und Seiten anderer Saga-Instanzen. Mit „+ n weitere“, Leerzustand samt
  „Unterseite anlegen“ und Aktualisierung, sobald sich der Seitenbaum ändert. Einrichten weiterhin im Web.

### Behoben – Linux: Erneutes Klingeln im Gruppenanruf klingelt wieder

- Lässt jemand im laufenden Gruppenanruf erneut klingeln („Erneut klingeln“, Server 2.5), klingelt die Linux-App wieder –
  auch wenn das erste Klingeln hier schon vorbei oder abgelehnt war (Live-Ereignis, Push und Abfrage beim Start). Die
  Klingeldauer zählt ab dem letzten Klingeln (`invite_since`), nicht ab dem Start des Anrufs; gezieltes Klingeln ist auch
  in großen Gruppen laut. Solange es klingelt, weicht die Leiste „Anruf läuft“ der Klingel-Leiste. Ältere Server: wie bisher.

### Geändert – iOS, Android: Seiten-Widgets wie im Web (Widget-Design-Runde)

- **Gleiche Gestaltung wie das Web:** Die Karte bleibt neutral. Eine gewählte Farbe färbt nur Ringe, Balken und Punkte, nicht
  mehr die ganze Fläche. Jedes Widget hat einen Kopf mit Symbol und Titel (leer = Name der Art) und eine Kontextzeile.
  Werte stehen in Textfarbe mit kleiner Einheit („42 Tage“, „2.250,00 €“) und brechen nicht um. Innenabstände und
  Mindesthöhen richten sich nach S/M/L. Nicht eingerichtete Widgets zeigen „… einrichten“ statt einer Warnung.
- **Je Art:**
  - Uhr mit Datum, analog mit Marken.
  - Countdown mit großer Zahl und „bis …“.
  - Fortschritt und Kennzahl mit gemeinsamem Balken und „+n %“ über dem Ziel.
  - Zitat in Serifenschrift mit Quelle.
  - Wetter schmal als Liste.
  - Gewohnheiten als Kreise (7 Tage) bzw. Heatmap (14/30 Tage), ohne Überlauf.
  - Anstehendes mit Tagesköpfen und einheitlicher Symbolspalte.
- **Diagramm (Widget und Datenbank-Ansicht):**
  - Farbpalette statt Grau; Optionsfarben erst ab zwei echten.
  - Ring mit Gesamtwert und Rechenart in der Mitte; Legende mit Werten.
  - Höhe nach S/M/L; lesbare Achsen.
  - Gestapelte Fläche stapelt.
  - Ziellinie mit „Ziel“.
  - Kontextzeile mit den Spaltennamen vom Server (`x_name`/`y_name`).
- **Spalten:** Umbruch nach Breite wie im Web (4 → 2×2, 3 → 2+1), Karten einer Reihe gleich hoch, am Handy 10 dp Abstand.
- **Nacharbeit Android:**
  - Wetter und Serie mit Linien-Symbolen wie im Web statt Emoji. TalkBack liest je Vorhersagetag eine Zeile.
  - Gewohnheits-Zellen melden ihren Zustand (abgehakt/offen).
  - Diagramme zeigen beim Tippen auf Balken, Punkt oder Segment ein Kästchen mit Kategorie und Wert (Kreis mit Anteil).
    Tippen daneben schließt es. TalkBack hat je Kategorie eine Marke „Name: Wert“.
  - Countdown wie im Web: nach Ablauf bzw. vor Beginn „Heute“ statt „Erreicht“/„Noch nicht begonnen“.
  - Kennzahl und Fortschritt nennen die Quell-Datenbank („Summe · Ausgaben“), sobald der Server `src_name` liefert.
  - Eigene Spaltenbreiten galten schon, solange die Spalten nebeneinander stehen (wie im Web).
- Behoben dabei: Die Ziellinie war in en/es/ru/th als Speicherziel übersetzt.
- **Nacharbeit (iOS):**
  - Kennzahl und Fortschritt nennen die Quell-Datenbank wie im Web („Summe · Projekte“ bzw. „Projekte“), sobald der
    Server sie mitschickt (`src_name`; ohne Zugriff oder auf veröffentlichten Seiten wie bisher).
  - Spalten mit eigenen Breiten: Widget-Karten einer Reihe sind auch dort gleich hoch (die Breiten galten am iPad schon).
  - „+ Block“ in gleich hohen Widget-Reihen nimmt keinen Platz mehr ein (die Reihe springt beim Zeigen nicht) und ist
    ohne Zeiger über das Kontextmenü erreichbar („Neuer Block am Ende dieser Spalte“).
  - VoiceOver: Diagramme lesen Kategorie und Wert statt Nummern; Anstehendes ohne Titel heißt „Unbenannt“.
  - Heatmap der Gewohnheiten: Tageszahlen im Kopf überlappen bei kleinen Zellen nicht mehr.
  - Unsignierte Test-Builds ohne Schlüsselbund holten bei jedem Start einen neuen Geräte-Schlüssel und verdrängten so
    ihre eigenen Geräte-Anmeldungen; jetzt höchstens einmal am Tag bzw. bei der nächsten Anmeldung.

### Neu – iOS, Android: SVG-Bilder und Dateilinks in Seiten

- **SVG in Bildblöcken** (Trilium-Import speichert bereinigte SVGs als Bild): bisher blieb der Kasten leer (iOS) bzw.
  ohne Bild (Android), weil UIImage/Coil kein SVG können. Jetzt zeigt eine nicht-interaktive WebView das SVG – ohne
  neue Bibliothek, ohne JavaScript, ohne Netz- und Dateizugriff, nur als `data:`-`<img>` mit CSP `default-src 'none'`
  (SVG im `<img>` führt kein Skript aus und lädt nichts nach), Seitenverhältnis aus width/height bzw. viewBox. Über
  3 MB: Platzhalter „Bild öffnen“. iOS gilt das auch für Titelbilder. Ein gemeinsamer flüchtiger Speicher für alle SVG-Ansichten (iOS),
  Seitenverhältnis und (Android) geladene SVGs werden zwischengespeichert, Android-Ansichten in Listen wiederverwendet.
- **Seitenlinks auf Dateien** (`/files/<24 hex>` im Text): iOS zeigte sie als einfachen Text; jetzt öffnen sie die Datei
  wie ein Anhang über die Server-Adresse (Vorschau/Download), beim Speichern bleibt der Link relativ. Android öffnete
  sie schon so.

### Behoben – iOS, Android: Geräte im Anruf (Ton-Weg, Rückkamera, Übergabe, Wärme)

- **Ton-Weg:** iOS zeigt den tatsächlichen Weg (auch nach Wechsel in CallKit, AirPods an/aus); mit Headset, Bluetooth oder
  Auto gibt es statt „Lautsprecher“ den Knopf **„Audio“** mit der System-Auswahl (auch iPad). Android wählt im
  Knoten-Anruf Lautsprecher/Hörer/Bluetooth über Telecom (vorher stellte das System die Wahl zurück); Ein- und Ausstecken
  überschreibt die Wahl nur, wenn ein Headset dazukommt oder die aktive Ausgabe wegfällt.
- **Android:** die eigene Vorschau ist mit der Rückkamera nicht mehr gespiegelt.
- **Übergabe:** verwirft der Server einzelne Ziele eines Signal-Bündels, holen die Apps die Teilnehmerliste neu; ältere
  Server (400) bekommen Schlüssel und Zustand nach der nächsten Liste erneut (begrenzt) – vorher blieb das Gegenüber nach
  einer Übergabe ohne Bild und Ton.
- **Wärme/CPU (Knoten):** die Kamera wird früher gedrosselt (ohne höchste Schicht, höchstens 15 fps), wenn das Gerät warm
  ist (Android ab MODERATE, iOS ab „ernst“) oder der Kodierer 20 s am Stück durch die CPU begrenzt ist; zurück nach 60 s
  ruhig. Bildschirmteilen bleibt unverändert. Die Anruf-Diagnose zählt bei iOS je Verbindung (nach einer Rückübernahme
  stand „OUT“ sonst bei 0).

### Behoben – iOS, Android: Knoten-Anruf kam nach Verbindungsverlust nicht wieder

- **Wiederaufbau nach Knotenverlust** (Gruppenanruf über einen einzigen Gjallarhorn-Knoten, Abbruch nach längerer
  Laufzeit): Der verlorene Knoten wurde gemieden, der Server bot dann keinen Kandidaten mehr an („kein Knoten“), die
  Beobachtung löste alle 0,5 s einen neuen Wechsel aus und brach den geplanten Versuch jedes Mal ab – Backoff und
  2-Minuten-Grenze griffen nie. Jetzt wird der verlorene Knoten nie gemieden (gibt es andere, kommt er zuletzt dran),
  die Beobachtung bleibt stumm, solange ein Versuch läuft oder geplant ist, und der Plan wird nicht mehr abgebrochen.
- **Backoff** 1/2/4/8/15 s mit ±20 % Zufall, erster Versuch sofort; zurückgestellt erst, wenn die neue Verbindung wieder
  Daten liefert (Verlust in den ersten 10 s zählt als Fehlversuch). Im Anruf steht „Verbindung wird wiederhergestellt …“.
- **429 vom Server** (`retry_after` im Body bzw. `Retry-After`) ist nicht mehr „kein Knoten“: nächster Versuch nach
  max(retry_after, Backoff), retry_after höchstens 60 s; ältere Server ohne Angabe: normaler Backoff.
- **Direkt nur, wenn das Horn ausfällt** (Server mit `horn_direct1`): nach 30 s ohne Knoten fragt die App
  `POST /api/calls/{id}/direct`; bei Erfolg (und für alle anderen über das Ereignis `call.topo`) werden die
  Knoten-Verbindungen geschlossen und der Anruf läuft direkt weiter (Angebote nur an größere Geräte-IDs), Hinweis
  „Anruf-Knoten nicht erreichbar – direkt verbunden“ bleibt stehen. `node_ready` → weiter über den Knoten; `limit`/`fed`
  → kein Direkt-Weg. Nur dann endet der Anruf nach 120 s mit „Die Verbindung zum Anruf-Knoten ließ sich nicht
  wiederherstellen.“ Ältere Server ohne `horn_direct1`: nur Wiederaufbau über Knoten, Ende nach 120 s.
- **Anrufstart ohne Knoten** (409 `fallback: "direct"`): Hinweis „Anruf-Knoten nicht erreichbar – direkt verbunden“
  (`horn_block: node`) bzw. „Gegenstelle veraltet – direkt verbunden“ (`old`, `peer`).
- **Föderierter Direkt-Chat:** meldet der Server `horn_dm_fed`, ruft die App auch dort über den Knoten an (`via: "horn"`);
  besteht der Server des Gegenübers auf Knoten, führt er den Anruf, sonst direkt wie bisher.
- Texte in de/en/es/ru/th; Regeln als reine Einheit (iOS `HornRecover.swift`, Android `HornRecover.kt`) mit Tests.

### Neu – iOS und Android: BookOrbit „Lesen“ (`bookorbit1`)

- **Widget „Lesen“** (`kind: "reading"`) wird nativ angezeigt statt „Widget – neuere Version nötig“: *Gerade am Lesen*
  (Cover, Titel, Autor:innen, Fortschritt; „und n weitere“), *Leseziel* (x / y im Jahr, ohne Ziel die gelesene Anzahl)
  und *Lesesträhne* (aktuell, längste, letzte 7 Tage). Ohne Verbindung, abgelaufen oder BookOrbit nicht erreichbar: ein
  freundlicher Hinweis, bei den ersten beiden mit „Einstellungen öffnen“. Bearbeiten wie bei den anderen Widgets im Web.
- **Heute:** Karte „Lesen“ mit bis zu drei Büchern und der Strähne – nur, wenn ein BookOrbit verbunden ist.
- **Einstellungen → BookOrbit** (iOS unter „Dienste“, Android eigene Unterseite): Adresse, Benutzername und Passwort
  einmal eingeben – der Server behält nur ein Token; bei abgelaufener Anmeldung neu anmelden, Trennen mit Rückfrage.
- Cover kommen immer über den Saga-Server (`/api/bookorbit/cover/<id>` mit der App-Sitzung) und werden wie andere Bilder
  zwischengespeichert; die Apps sprechen nie selbst mit BookOrbit. Nur mit Servern, die `bookorbit1` melden.

### Behoben – iOS: leerer Chat-Verlauf

- **Nachrichtenfläche blieb leer** (lange Direkt-Chats mit vielen Anruf-Einträgen und Bildern, beim Öffnen bzw. nach der
  Rückkehr in die App; erst „Suchen“ zeigte die Nachrichten): Der anfängliche Scroll-Anker am unteren Rand ließ den
  Verlauf nach dem ersten Laden außerhalb der aufgebauten Zeilen stehen. Der Anker ist weg; der Verlauf springt beim
  ersten Füllen und nach jedem Neuladen gezielt ans Ende, kurze Chats stehen weiter unten. Zusätzlich prüft ein Wächter
  ~1 s nach Laden, Rückkehr oder Änderung, ob etwas zu sehen ist – sonst ans Ende springen, notfalls die Liste neu
  aufbauen – und meldet das (Fehlerberichte `warn` „chat_blank“, nur Größenklasse und Ergebnis, keine Inhalte oder
  Kennungen).

### Geändert – Android: Design-Runde 6 (Tablet) – Nachtrag

- **Ansichts-Pillen einer Datenbank:** passen sie nicht in die Zeile (Tabelle neben dem Zeilen-Blatt, Phone), fallen
  zuerst die Symbole weg – „Alle“ ist dann nicht mehr abgeschnitten; reicht das nicht, bleibt das Wischen mit Verlauf.
- **Seitenbaum:** geht der Baum unter der festen Fußzeile weiter, blendet ein Verlauf die letzte Zeile aus statt sie halb
  verdeckt stehen zu lassen.
- **Heute:** „Weitermachen“-Karten ab 600 dp Breite 184 statt 140 dp breit – lange Wörter werden nicht mehr getrennt.
- **Anmeldung als Karte:** mit großer Schrift auf niedriger Fläche (Tablet quer, 130 %) dichter (Logo 72 dp, engere
  Abstände), damit sie nicht bis zur Gestenleiste reicht.
- **Zeilen-Blatt:** Zurück schließt bei offener Schublade zuerst die Schublade; ein Link im Blatt auf die umgebende
  Datenbank-Seite schließt das Blatt (vorher passierte nichts).

### Geändert – Apps: Titelbild-Galerie

- **Kein Zufalls-Titelbild für Kopien:** Konflikt-Kopien (Android, Linux) und „Chat → Seite“ (Android, iOS) schicken beim
  Anlegen `cover: null` – zufällige Galerie-Bilder bekommen nur Seiten, die man selbst neu anlegt.

### Geändert – Android: Design-Runde 6 (Tablet) – Navigation

- **Rail hochkant (600–840 dp) wie die Phone-Leiste:** Heute · Seiten · Suchen · Chats (mit Zähler), unten
  Einstellungen. „Seiten“ öffnet den Seitenbaum als Schublade (der Menü-Knopf oben in der Rail entfällt) und ist
  markiert, solange eine Seite offen ist; Aufgaben, Termine und Dienste stehen in der Schublade. Benachrichtigungen
  über die Glocke im Kopf – keine doppelte Glocke mehr, keine Lupe neben „Suchen“.
- **Chats quer (ab 840 dp):** Im Bereich Chats klappt die feste Seitenleiste dezent zur Rail ein (ohne Animation bei
  „Animationen entfernen“), die Chat-Liste ist 320–360 dp breit, der Chat bekommt den Rest. Beim Tippen im Chat
  steht nur der Chat; Entwurf und Scrollstand bleiben erhalten.
- **Leerer Chat-Bereich:** „Kein Chat ausgewählt“ mit Symbol, kurzem Text und „Neuer Chat“ statt nacktem Hinweis.
- **Anmeldung auf dem Tablet** als Karte (höchstens 480 dp) in der Mitte, weiterhin scrollbar mit Tastatur; Phone
  unverändert.
- **Titel fluchten mit dem Inhalt:** Bei zentrierter Inhaltsspalte (Aufgaben, Termine, Benachrichtigungen,
  Einstellungen) stehen Titel und Aktionen der App-Leiste über der Spalte statt am Rand.

### Geändert – Android: Design-Runde 6 (Tablet) – Heute und Datenbank-Zeilen

- **Heute zweispaltig:** Ab 840 dp verfügbarer Breite stehen links die Termine und rechts die Aufgaben mit
  Schnelleingabe (je höchstens 480 dp, Block mittig); Begrüßung, Schnellaktionen und „Weitermachen“ bleiben darüber.
  Beide Spalten scrollen gemeinsam mit dem Kopf; TalkBack liest erst die Termine, dann die Aufgaben. Schmaler bleibt
  es einspaltig wie bisher.
- **Datenbank-Zeile als Seitenblatt:** Ab 840 dp öffnet ein Tipp auf eine Zeile (Tabelle, Liste, Board, Galerie,
  Kalender – in der Datenbank-Seite und in eingebetteten Datenbanken) die Zeile rechts als Blatt (480–560 dp); die
  Ansicht bleibt links sichtbar und bedienbar, die offene Zeile ist markiert. Im Kopf des Blatts: Schließen,
  „Vorige/Nächste Zeile“ in der aktuellen Sortierung und Filterung und „In voller Größe öffnen“. Zurück schließt erst
  das Blatt. Inhalt und Bearbeiten wie auf der Zeilenseite; Änderungen erscheinen gleich in der Ansicht. Wird das
  Fenster schmaler (Drehen), öffnet die Zeile als ganze Seite. Telefon und 600–840 dp unverändert.
- **Eigenschaften der Zeilenseite:** Zeilen mindestens 48 dp hoch, Tipp-Rückmeldung über die volle Breite, leere Werte
  als „Hinzufügen …“.

### Geändert – Android: Design-Runde 5 „Chats & Anrufe“

- **Chat-Liste zeigt die letzte Nachricht:** „Du: …“, „Name: …“, „Foto“, „Sprachnachricht 0:12“, „Verpasster Anruf“
  aus dem lokal entschlüsselten Stand (verschlüsselt gespeichert, beim Abmelden gelöscht); unter Einstellungen > Chats
  auf „Nur Art der Nachricht“ umstellbar.
- **Neuer Chat als Vollbild-Suche** mit „Neue Gruppe“ und „Gruppe aus deinen Teams“; Treffer reagieren beim ersten Tipp.
- **Chat-Info für Direkt-Chats** (Tipp auf den Kopf): Medien, Stummschalten, Automatisch löschen mit aktuellem Wert,
  Sicherheitsnummer, Archivieren, Sperren/Melden. Das ⋮-Menü im Chat hat höchstens sechs Einträge.
- **Anhänge:** Blatt mit Kacheln (Galerie mit Fotos und Videos, Kamera, Datei, Seite, Immich, Einfügen), gewählte Bilder
  als Vorschaureihe über dem Eingabefeld.
- **Bedienung:** Blase nach rechts wischen zum Antworten; Langdruck auf einen Link öffnet das Menü; Linien-Symbole statt
  Emoji (Reaktionen bleiben); Mitteilungs-Frage erst im Chat mit Nachrichten.
- **Anruf-Bildschirm:** einheitliche Umschalter (an = hell, aus = dunkel und durchgestrichen) mit Gerätenamen, vier
  Hauptknöpfe plus „Mehr“ (Teilen, Layout, Teilnehmende, Kamera wechseln …), „Kamera wechseln“ auch auf dem eigenen
  Bild, Audio-Ausgabe mit Auswahl (Tablets ohne Hörer ohne Lautsprecher-Knopf), Infozeile nur mit Dauer und Hinweis bei
  schwacher Verbindung, Weg und Ton-Diagnose im Blatt „Verbindungsdetails“; eingehender Video-Anruf mit „Nur Ton“.

### Behoben – Android: Display am Ohr

- **Reine Tonanrufe schalten das Display am Ohr aus:** Solange ein Anruf klingelt (ausgehend), verbindet oder läuft,
  der Ton über den Hörer kommt und weder Kamera, Bildschirmfreigabe noch Videoraster aktiv sind, hält die Anruf-Ansicht
  eine Näherungssperre (nicht beim eigenen Klingeln, nicht im Bild-im-Bild oder im Hintergrund; Freigabe beim Ende,
  Sicherung nach 4 h).

### Geändert – Android: Antworten aus der Mitteilung (Design-Runde 5)

- **Antworten direkt aus der Chat-Mitteilung:** Chat-Mitteilungen (Person und Gruppe, auch über Servergrenzen) haben
  neben „Als gelesen markieren“ die Aktion „Antworten“ mit Eingabefeld. Gesendet wird im Hintergrund ohne geöffnete App
  über denselben Weg wie im Chat (Ende-zu-Ende verschlüsselt); die Mitteilung zeigt die eigene Antwort als Zeile „Du“,
  und der Chat gilt als gelesen. Ab Android 12 lässt Android vor dem Senden entsperren.
- **Bei Fehler geht nichts verloren:** Der Text liegt sofort als Entwurf im Eingabefeld des Chats, die Mitteilung zeigt
  eine kurze Fehlerzeile. Netzfehler versucht die App später erneut (bis etwa zwei Stunden, übersteht einen Neustart
  der App); wer den Text im Chat selbst sendet oder löscht, übernimmt – dann wird er nicht doppelt gesendet.
- Ohne Chat-Schlüssel auf diesem Gerät (Chats hier nicht eingerichtet, Gerätegrenze) gibt es keine Antworten-Aktion;
  der Sperrbildschirm bleibt neutral (öffentliche Fassung ohne Inhalt und ohne Aktionen).

### Geändert – Android: Push-Nutzlast 2 und Chat-Gerätegrenze (Server 2.5)

- **Mitteilungstexte in der App-Sprache aus Feldern:** Mit Server-Nutzlast 2 (`v: 2`) baut die App den Satz aus Art,
  Name (`actor`, nur wenn „Namen zeigen“ an ist) und Anzahl (`n`); die Satzerkennung bleibt nur für ältere Server.
  Ohne `actor` nie ein Name. Bei Chats ohne Namen zählt die Mitteilung mit der Zahl des Servers.
- **Abo mit Sprache und Fähigkeit „update“:** Meldet der Server `payload: 2`, schickt die App beim Anlegen/Erneuern
  `lang` (App-Sprache, bei „System“ leer) und `caps: ["update"]`; bestehende Abos werden einmal still nachgezogen,
  ein Sprachwechsel in der App erneuert das Abo.
- **Gelöschte Chat-Nachrichten:** Aktualisierungen (`update: true`) passen die schon gezeigte Chat-Mitteilung still an
  (Zahl, Zeilen gekürzt) bzw. schließen sie (`removed`) – ohne Ton/Vibration; ist keine sichtbar, erscheint nichts.
  Die Glocke ersetzt bzw. entfernt die Zeile live (`notification.changed`) und übernimmt die Zähler.
- **Chat-Gerätegrenze beim Koppeln:** Statt endlos zu warten zeigt das neue Gerät „Du hast schon {max} Chat-Geräte …“
  mit Knopf zu „Chats & Geräte“ (Anfrage, Abfrage `failed`, Wiederherstellung, live `chat.link`); das bestätigende
  Gerät zeigt dieselbe Meldung als Dialog. An der Grenze steht der Hinweis schon beim Öffnen der Einrichtung, und
  „Chats & Geräte“ zeigt dem neuen Gerät die Liste zum Entfernen sowie „n von max Geräten“.

### Geändert – iOS/iPadOS: Grenze der Chat-Geräte, Sprache der Mitteilungen

- **Chat-Geräte an der Grenze** (Saga-Server 2.5: 409 `device_limit`): Koppeln, Wiederherstellungsschlüssel und das
  bestätigende Gerät zeigen jetzt „Du hast schon {max} Chat-Geräte. Entferne ein altes Gerät unter „Chats & Geräte“.“
  mit Knopf „Geräte verwalten“. Das neue Gerät hört bei `failed` sofort auf zu warten (vorher: „abgelaufen oder
  abgelehnt“ ohne Grund); unbekannte Zustände beenden das Warten wie bisher. Meldet der Server
  `limits.devices_count`, warnt schon die Einrichtung, und „Chats & Geräte“ zeigt „n von max Chat-Geräten“.
- **Mitteilungen in der App-Sprache:** Server mit `payload` ≥ 2 bekommen beim APNs-Abo `lang` (App-Sprache bzw.
  bevorzugte unterstützte Systemsprache); ändert sich die Sprache, wird das Abo erneuert. Stille Aktualisierungen
  (`caps: ["update"]`) meldet die App noch nicht an. Ältere Server: alles wie bisher.

### Geändert – Android: Design-Runde 4 r4-settings „Einstellungen“

- **Einstellungen als Kategorien** statt einer langen Liste: oben Konto-Kopf, „Allgemein“ mit Sprache und
  **Darstellung (Hell/Dunkel/System, neu)**, dann Benachrichtigungen ›, Chats ›, Sicherung ›, Nextcloud › (nur wenn
  der Server sie anbietet), Konto ›, Info ›. Keine doppelte Ebene „Einstellungen“ → „Einstellungen“ mehr.
- **Benachrichtigungen klar getrennt:** „Systemmitteilungen auf diesem Gerät“ (Zustellung & Ruhezeiten, Link in die
  Android-Einstellungen der Mitteilungen) und „Was Saga dir meldet“ (Konto-Einstellung, gruppiert nach Seiten &
  Kommentare, Erwähnungen, Chats & Anrufe, Aufgaben, Weitere).
- **Abmelden** steht als Textknopf in Fehlerfarbe am Ende von „Konto“ (mit Rückfrage), nicht mehr als große Fläche.
- Nachbesserung: Abschnittsüberschriften (z. B. „Systemmitteilungen auf diesem Gerät“, „Benachrichtigungen &
  Chats“) brechen um statt mitten im Wort mit „…“ abgeschnitten zu werden; keine Silbentrennung.

### Geändert – Android: Design-Runde 4 „r4-today“ (Heute, Suchen, leere Zustände)

- **Heute wie im Web:** Gruß mit Vorname („Guten Tag, Anna“), Schnellaktionen Neue Seite · Aus Vorlage … · Aufgabe ·
  Termin (vorhandene Abläufe), „Weitermachen“ mit den zuletzt geöffneten Seiten als Karten. Ohne Termine steht
  nur noch eine Zeile „Keine Termine heute“ mit „+ Termin“.
- **Suchen mit Kontext:** jeder Treffer zeigt Typ (Seite, Datenbank, Eintrag, Vorlage) mit Symbol und den Pfad
  („Aufgaben & Projekte › Projekte“); Vorlagen stehen in einem eigenen Abschnitt. Ausschnitte ohne führendes „…“,
  ohne angeschnittenes Wort und ohne Emoji-Reste aus Datenbank-Zellen. Ein Begriff „Suchen“ (Titel und Feld);
  Fokus und Tastatur sind beim Öffnen sofort da.
- **Leere Zustände einheitlich** mit Symbol, Hinweis und Aktion: Termine („Neuer Termin“), Dienste & Links
  (Erklärung und „Link hinzufügen“), Papierkorb („Nichts im Papierkorb“).
- **„Dienste & Links“** statt „Dienste“/„Lesezeichen“: Titel, Knopf „Link hinzufügen“, Dialog „Neuer Link“.

### Geändert – Android: Design-Runde 4 r4-nav „Navigation“

- **Untere Leiste am Phone** wie das Web am Handy: Heute · Seiten · Suchen · Chats (mit Zähler ungelesener
  Gespräche). „Seiten“ öffnet die Seitenleiste mit dem Baum. Im Editor, in einer Unterhaltung und bei offener
  Tastatur ist sie ausgeblendet; das Tablet behält die Rail.
- **Glocke im Kopf** der Hauptziele mit Zähler; sie öffnet die Benachrichtigungen als Blatt von unten, „Alle
  anzeigen“ führt zum bisherigen Bildschirm. Ohne untere Leiste (Tablet) steht dort auch die Lupe.
- **Seitenleiste entschlackt:** oben das Suchfeld „Suchen“, als Hauptpunkte nur noch, was nicht unten liegt
  (Phone: Aufgaben, Termine), dann Favoriten und Seitenbaum mit „+ Neue Seite“ darunter, unten eine feste
  Fußzeile (Dienste & Links, Graph, Papierkorb, Einstellungen). „Zuletzt“ steht nur noch auf Heute.
- **Seitenbaum:** jede Zeile hat ein „⋮“-Menü (Favorit, Unterseite, Aus Vorlage, Verschieben); der Langdruck bleibt.
- **Papierkorb** ist ein eigener Bildschirm mit Zurück statt eines Vollbild-Dialogs.
- **Kontomenü am Avatar** wie im Web: Name und Server, Sprache ›, Darstellung ›, Einstellungen,
  Admin-Bereich ↗ (nur für Admins), Abmelden mit Rückfrage.
- Nachbesserung:
  - Das „⋮“-Menü im Seitenbaum öffnet am Knopf (nicht mehr am linken Rand), Einträge mit Symbolen.
  - Der Chats-Zähler zählt ungelesene **Gespräche**, nicht Nachrichten; TalkBack sagt „1 ungelesenes Gespräch“.
  - Fußzeile der Seitenleiste in zwei Reihen mit Symbol und Beschriftung nebeneinander – keine Silbentrennung
    („Einstellun-gen“) mehr, auch bei großer Schrift und auf dem Tablet.
  - Papierkorb öffnet mit Zurück-Pfeil; Zurück führt zum vorherigen Ziel. Eine aus „Seiten“ geöffnete Seite führt
    mit Zurück wieder zum Leistenziel (z. B. Chats) statt nach Heute.
  - Aufgaben-Zähler in der Seitenleiste golden wie auf Heute; rot nur „N überfällig“ mit Wort.
  - „Darstellung ›“ im Kontomenü ist ein Untermenü mit drei Optionen (statt Dialog), die Wahl gilt sofort.
  - Suchen: Datenbanken ohne Ausschnitt aus Spaltenbeschriftungen.

### Geändert – Android: Design-Runde 4 r4-notify „Mitteilungen“

- **Glocke als Blatt von unten, gebündelt wie im Web:** eine Zeile je Gespräch, verpassten Anrufen eines Chats oder
  Kommentaren einer Seite („4 neue Nachrichten (von Bruno, Clara)“), Abschnitte „Neu“ und „Früher“, Anzahl und Zeit.
  Antippen öffnet das Ziel und markiert die ganze Zeile gelesen; „Alle gelesen“ erscheint nur, wenn es Ungelesenes
  gibt; „Alle anzeigen“ führt zum (ebenfalls gebündelten) Bildschirm. Der Zähler zählt Zeilen statt einzelner
  Mitteilungen. Mit älteren Servern (ohne Bündelung) bleibt die Liste einzeln.
- **System-Mitteilungen getrennt einstellbar:** eigene Kanäle „Chats“, „Erwähnungen & Kommentare“ (bisheriger Kanal,
  Einstellungen bleiben), „Aufgaben & Termine“ und „Verpasste Anrufe“; neue Kanäle übernehmen die bisherigen
  Einstellungen. Chats als Unterhaltung (mehrere Nachrichten eines Chats in einer Mitteilung), je Bereich eine
  Sammel-Mitteilung, Aktion „Als gelesen markieren“ ohne App-Start. Was anderswo gelesen wird, verschwindet auch hier.
- **Nachbesserung:** Mitteilungstexte in der App-Sprache statt in der Sprache des Kontos (die App erkennt die Sätze des
  Servers und baut sie neu). Kommentar-Mitteilungen zeigen als Titel die Seite bzw. die Person statt „Saga“.
  Chat-Mitteilungen zeigen die schreibende Person (1:1: das Gegenüber, Gruppen: Gruppenname als Titel) – auch wenn die
  App im Hintergrund noch nichts geladen hat; mit „Namen zeigen“ aus neutral „Neue Nachricht“. Mehrere Nachrichten
  einer Person als eine Zeile mit Zahl. Chats erscheinen unter „Unterhaltungen“ (Shortcut je Chat, beim Entfernen des
  Chats, beim Abmelden und mit „Namen zeigen“ aus wieder weg). Kanäle in Gruppen „Mitteilungen“, „Anrufe“, „Hintergrund“ statt „Other“.
  Glocken-Blatt öffnet ganz, „Alle anzeigen“ steht fest unten über der Gestenleiste. Wegwischen zählt die
  Sammel-Mitteilung neu; „Als gelesen markieren“ wirkt nur noch für das Konto, für das die Mitteilung kam.

### Geändert – Android: Design-Runde 3 „Editor“

- **Werkzeugleiste neu aufgeteilt:** links scrollend „+ · Typ · Fett/Kursiv/Unterstrichen/Durchgestrichen · Link ·
  @ · Farbe“ als Liniensymbole (aktiv hervorgehoben), rechts fest nur „⋮ Block“ (Nach oben, Nach unten, Verschieben
  nach …, Typ ändern, Blockfarbe, Löschen) und „Fertig“. Ein Farb-Knopf mit den Abschnitten „Markierter Text“ und
  „Ganzer Block“. Hoch/Runter/Löschen bleiben als Bedienhilfe-Aktionen erreichbar.
- **Speicherstatus** als Wolke (kurz „Gespeichert“) statt Haken.
- **„/“-Menü wie im Web:** Symbol, Name und Kurzbeschreibung, nach Gruppen, erster Treffer hervorgehoben (↵).
  Es öffnet über der Zeile, wenn darunter kein Platz ist, und wird nie von der Werkzeugleiste verdeckt. „+“ zeigt
  dieselbe Liste (Phone: Blatt mit Suche).
- **Ruhigerer Seitenkopf:** „Symbol/Titelbild hinzufügen“ und „+ Tag“ nur bei Fokus auf den Kopf, sonst im
  Seitenmenü. Datenbanken mit kompaktem Kopf (Symbol und Titel in einer Zeile, Meta einzeilig). Leere Seiten und
  Datenbankzeilen zeigen „Notizen hinzufügen – oder / für Blöcke“.
- **Listen:** eine gemeinsame Markerspalte (28 dp) für Punkt, Nummer und Kästchen; Checklisten so dicht wie
  Aufzählungen.
- **Formate ohne Markierung:** Fett/Kursiv/Unterstrichen/Durchgestrichen wirken ohne Auswahl auf das nächste Tippen;
  der Knopf zeigt den Zustand an der Schreibmarke. Formatierte Markierungen sind sofort sichtbar. Im Farbmenü
  „Textfarbe …“ und „Blockfarbe …“; bei der Suche im „/“-Menü keine Gruppenköpfe; die Treffer sind für TalkBack als
  Aktionen am Textfeld erreichbar.
- **Behoben:** Rücktaste in einem leeren Absatz konnte den Block darunter (z. B. ein Bild) löschen, wenn die
  Tastatur sie doppelt meldete.
- **Behoben:** Nach Enter am Anfang eines Listenpunkts und Rücktaste im neuen leeren Punkt zeigte die App einen
  gefüllten Punkt leer an (das Dokument war richtig; der Fehler überstand sogar „Neu laden“). Listenpunkte gleichen
  sich jetzt mit dem Dokument ab; „Neu laden“ und „Version wiederherstellen“ setzen alle Textfelder neu auf.
- **Aktive Zustände sichtbar:** aktive Format-Knöpfe, getönte Knöpfe („Übernehmen“) und gewählte Segmente in
  Gold-Soft (Format-Knöpfe zusätzlich mit goldenem Rand); „Gespeichert“ blendet ein, ohne abgeschnitten zu werden;
  der Verlauf am Ende der Werkzeugleiste liegt nur über einem angeschnittenen Knopf.

### Geändert – Android: Design-Runde 3 „Datenbank-Ansichten“

- **Tabelle auf dem Handy als kompakte Liste:** unter 600 dp Titel groß, darunter bis zu drei Eigenschaften (Status,
  „Start 02.11.“, Person, Fortschritt); im Ansichten-Menü schaltet „Als Tabelle“ je Ansicht auf die volle Tabelle
  (lokal gemerkt). Gilt auch für eingebettete Datenbanken.
- **Tabelle:** Spalten rasten beim Wischen ein, Linie und leichter Schatten an der fixierten Titelspalte, schmalere
  Auswahl- und Datumsspalten mit Kurzdatum.
- **Tabelle (Tablet):** am Ende der weiteren Spalten keine Lücke mehr zwischen sichtbaren Spalten.
- **Ansichten-Pillen** blenden am Rand aus und scrollen zur aktiven Ansicht. **„Neuer Eintrag“** als zweigeteilter
  Knopf mit Spalt (beide Teile 48 dp).
- **Board/Galerie:** Datum mit Kurzlabel bzw. als Zeitraum „16.11. → 18.12.2026“; Board-Spalten rasten ein (Handy:
  Bildschirmbreite − 48 dp). **Kalender auf dem Handy:** Punkte statt gekürzter Texte, darunter immer die
  Tagesagenda (heute vorausgewählt).

### Geändert – Android: Design-Runde 3 „Datenbank-Dialoge“

- **Eine Regel für Auswahl-Dialoge:** Einfachauswahl übernimmt sofort; außerhalb tippen verwirft immer (bisher
  speicherte die Mehrfachauswahl dabei). Gab es Änderungen, kommt „Änderungen verworfen · Rückgängig“. „Leeren“ bzw.
  „Löschen“ steht links abgesetzt, rechts nur Abbrechen und Übernehmen/Speichern – auch „Aufgabe löschen“.
- **Knopfzeile:** bei normaler Schrift passen Leeren · Abbrechen · Übernehmen in eine Zeile; die Datums-Schnellwahl
  blendet am Dialogrand weich aus statt hart abzuschneiden.
- **Optionszeilen** mindestens 56 dp mit Radio (einfach) bzw. Checkbox (mehrfach) links; Bedienungshilfen lesen den
  Zustand mit.
- **Datum direkt im Kalender** mit Schnellwahl „Heute“, „Morgen“, „Nächste Woche“ (2 Taps, eine Zeile) und den
  Schaltern „Mit Uhrzeit“ und „Enddatum“ darunter. Mit Enddatum bleibt es derselbe Kalender: „Start“/„Ende“ wählen,
  welcher Tag gesetzt wird, darüber der Zeitraum kompakt („2.–5. Nov. 2026“).
- **Nachbesserung:** Die Tabelle zeigt keine angeschnittenen Spalten mehr (der Pfeil springt zur nächsten ganzen
  Spalte), Relationen einzeilig ohne Wortbruch. „Übernehmen“ ist überall hervorgehoben, Knopftexte brechen nie um.
  Ansichten-Menü am ⋮-Knopf, „Als Tabelle“ lässt das Menü offen. Gewählte Personen sichtbar markiert.
- **Filter und Sortieren** als Bottom Sheet: eine Karte je Regel mit Klartext-Kopf („Status · ist nicht ·
  Abgeschlossen“) und ✕, Felder als Auswahllisten, unten „+ hinzufügen“ und „Übernehmen“.
- **Eigenschaften einer Zeile** mindestens 48 dp, leere Werte als „Hinzufügen …“, Hover mit Maus/Trackpad.

### Geändert – Android: Design-Runde 2 „Saga-Look“ (Farben und Ecken wie im Web)

- **Grundton Schiefergrau wie im Web:** Text, Nebentext, Flächen und Ränder kommen jetzt aus den Web-Tokens (hell:
  Papier mit weißen Karten, kühler Schiefer-Text; dunkel: hellerer Text, gedämpfter Nebentext). Gold bleibt.
  Nebentext erreicht auf allen Flächen mindestens 4,5:1, Feldränder 3:1.
- **Ecken wie im Web:** Steuerelemente 6 dp, Karten und Menüs 10 dp, Blätter und Dialoge 16 dp.
- **Signalfarben** (ok, Warnung, Fehler, überfällig, Info, Anruf grün/rot) als gemeinsame Werte wie im Web;
  Fehlertexte nutzen die gut lesbare Rotstufe.
- **Nachbesserung:** Alle Knöpfe (über `SagaButton`/`SagaTextButton`/… mit 6 dp statt Material-Pille), die gewählte
  Zeile der Seitenleiste und die Suchfelder haben 6 dp. Anhang-Menü im Chat mit Symbol an jedem Eintrag.
  Fortschrittsbalken mit sichtbarer Spur (auch dunkel). Der Pfeil „Weitere Spalten“ der DB-Tabelle hat eine eigene
  Spalte und verdeckt keine Spaltenüberschrift mehr.

### Geändert – Android: Design-Runde 2 „Saga-Look“ (Symbole)

- **Liniensymbole wie im Web:** `tools/icons-android.py` erzeugt aus `static/icons.js` des Servers (plus
  Android-Ergänzungen in `tools/icons-android-extra.json`, gleicher Stil) VectorDrawables `si_*` (Strich 1,75, runde
  Enden); `SagaIcons`/`SagaIcon` sind die eine Quelle in der App. Die ganze App nutzt sie (Heute mit Sonne, Aufgaben,
  Termine, Chats …); Favorit als gefüllter Stern, damit der Zustand nicht nur an der Farbe hängt.
- **Navigation, Heute, Aufgaben, Einstellungen, Graph, Suche, Teilen, Mitteilungen, Kommentare und Dienste** mit
  Liniensymbolen; Heute auch in der schmalen Leiste mit Sonne. Leere Zustände, Aufklapp- und Extern-Pfeile sowie
  die Mitteilungszeilen zeigen Symbole statt Emojis und Zeichen (▾ ↗ 💬). Live-Lämpchen in den Signalfarben.
- **Seiten und Datenbanken:** alle Symbole als Liniensymbole; die Ansichtsreiter zeigen Tabelle, Board, Liste,
  Galerie, Kalender, Diagramm und Zeitleiste als Symbol statt ▦ ▥ 🗓; Emoji-Bedienzeichen (⛔ 🔒 📎 ↗ ✓ 🗓 💬+)
  sind Symbole mit Vorlesetext. Favorit als Linien-Stern in Gold. Ecken und Karten wie im Web (6/10 dp).
- **Anruf und Besprechung:** alle Knöpfe und Hinweise mit den Liniensymbolen (Hörer, Mikrofon, Kamera, Teilen,
  Lautsprecher …); die dunkle Anruf-Bühne nimmt ihre Farben aus den Web-Werten (`--cl-*`), Ecken wie im Web
  (Kacheln 14 dp, Chips als Pille). Gold in Widgets und Mitteilungen kommt aus dem gemeinsamen Akzent.
- **Chats:** alle Bedien-Symbole (Material, eigene `ic_*`, Glyphen wie 📌 🔔 🔕 📷 🎥 ⛔ 🗑 ⏳ ⚠ 📎 ⓘ ▶ ❚❚) sind
  Saga-Liniensymbole; Ecken als Saga-Radien. Zahl-Badges stummer bzw. archivierter Chats sind jetzt gut lesbar
  (vorher 3,5:1), Reaktionswahl und Abspielen von Sprachnachrichten haben 48-dp-Ziele.

### Geändert – Android: Chat-Blasen wie im Web (Design-Runde 2 „Saga-Look“)

- **Blasen hell mit feinem Rand:** fremde in Kartenfarbe, die eigene leicht goldgetönt (16 % Gold, Rand 35 %), hell
  und dunkel – das schwere Olivbraun im Dunkelmodus ist weg. Zeit, „bearbeitet“ und Haken erreichen mindestens 4,5:1.
- **Links/rechts sofort erkennbar:** Blasen höchstens 80 % breit (max. 520 dp) mit freier Gasse von 48 dp zur
  Gegenseite, auch für Sprachnachrichten, Dateien und im Gruppenchat. Reine Bilder mindestens 200 dp breit.
- Antwort-Zitat mit Goldstrich wie im Web, Linkvorschau mit feinem Rand.

### Geändert – Android: Design-Runde 1 „Vertrauen & schnelle Gewinne“ (Navigation, Anmeldung)

- **Aufgabenzahlen stimmen überein:** Kopf, Zahl und Liste auf „Heute“ zählen dieselbe Liste; das Badge in der
  Seitenleiste zählt wie im Web „fällig heute + überfällig“.
- **Aufgaben** auch mit Aufgabenquellen gruppiert (Überfällig, Heute, Morgen, Später, Ohne Datum). Rot heißt nur noch
  „Überfällig · …“ (mit Wort), hohe Priorität zeigt eine kleine Flagge; TalkBack sagt beides an.
- **Offline sichtbar:** Leiste oben „Offline – du siehst den Stand von …“ (nach 3 s ohne Verbindung), „Aktualisieren“
  meldet offline „Keine Verbindung“ mit „Erneut versuchen“. Das Live-Lämpchen zeigt offline einen Ring statt Punkt.
- Schublade öffnen schließt die Tastatur.
- **Anmeldung:** oben ausgerichtet (springt nicht mehr mit der Tastatur), QR-Code abgesetzt, Fehler direkt am Feld
  mit klarer Ursache (kein Netz, Adresse nicht gefunden, Server antwortet nicht, kein Saga-Server), QR-Hilfe als Blatt.
  Logo, Feld und Knöpfe bleiben beim Öffnen der Tastatur stehen; ist wenig Platz (Tablet quer), scrollen Feld und
  „Anmelden“ über die Tastatur. Enter (auch Hardware-Tastatur) startet die Anmeldung.
- Nachbesserung: In der Gruppe „Überfällig“ fehlt das doppelte „Überfällig ·“, neben der (jetzt goldenen) Flagge kein
  Text „hohe Priorität“ mehr. Die Offline-Leiste liegt unter der Statusleiste in ruhiger Fläche, das Live-Lämpchen
  pausiert, solange sie steht.
- Benachrichtigungen: Ungelesene deutlicher und für TalkBack angesagt, „Alle gelesen“ nur bei Ungelesenen.
  Konto-Avatar in der Seitenleiste wird als „Konto: Name“ vorgelesen.

### Geändert – Android: Chats & Anrufe (Design-Runde 1)

- Gescheiterter Anruf: Der Endbildschirm bleibt mit einer verständlichen Meldung stehen, mit „Erneut anrufen“ und
  „Schließen“ (schließt nach 30 s ohne Eingabe); der technische Grund (TURN/Admin) steht unter „Details“. Der
  Verlaufseintrag zeigt die Richtung als Symbol, Fehler in Fehlerfarbe und bei eigenem Anruf „Erneut anrufen“.
  Das gilt auch beim Anrufer, wenn die Gegenseite den Verbindungsfehler zuerst meldet; nach „besetzt“, „abgelehnt“
  oder „keine Antwort“ bietet der Endbildschirm ebenfalls „Erneut anrufen“. „Erneut anrufen“ ist ein tonal
  gefüllter Knopf, „Schließen“ umrandet, alle mindestens 48 dp hoch.
- Tastatur verdeckt nichts mehr: Wiederherstellungsschlüssel (mit Hinweis am Feld „Letzte 4 Zeichen“ und „Fertig“ auf
  der Tastatur) und Chat-Dialoge mit Textfeld (neuer Helfer `ui/common/ImeDialog.kt`).
- Chat-Kopf mit Online-Stand zeigt nur „online“ bzw. „zuletzt online …“ plus Schloss; der Verschlüsselungshinweis steht
  für Bedienungshilfen in der Beschreibung.
- TalkBack: Jede Blase wird als „Du/Name: Text, Zeit, Status“ vorgelesen, ohne leeres Antippen; Antworten, Reagieren und
  Kopieren als Aktionen. Stummschalten-Untermenü mit Radio-Auswahl.
- „Gesperrte Personen“ jetzt im ⋮-Menü der Chat-Liste; einheitlich „Ende-zu-Ende-verschlüsselt“.

### Geändert – Android: Editor und Datenbanken barrierearmer (Design-Runde 1)

- Silbentrennung und Absatz-Umbruch in allen Textstilen: lange Wörter brechen mit Trennstrich statt mitten im Wort um.
- TalkBack: Seitentitel und Überschrift-Blöcke (auch Toggle-Überschriften) sind Überschriften, beim Lesen wie Bearbeiten.
  Das Seitensymbol heißt „Seitensymbol: …“ mit der Aktion „Seitensymbol ändern“.
- Options- und Status-Chips wie im Web: farbiger Text auf zarter Fläche, 6-dp-Ecken; alle neun Farben hell und dunkel
  mindestens 4,5:1 (mit Unit-Test).
- Nebentexte in Seiten und Datenbanken („Leer“, Nachbarmonatstage, Widget-Quellen) in `onSurfaceVariant` statt `outline`.
- Seitenkopf: „Tag“ mit Hinzufügen-Symbol und Aktion „Tag hinzufügen“; „Tag entfernen“, „Symbol/Titelbild
  hinzufügen“ und Tag-Vorschläge mit 48-dp-Zielflächen.
- Datenbank: Pfeil „Weitere Spalten“ 48 × 48 dp mit freiem Platz am Ende; Zähler an Filter/Sortierung in Gold statt
  Rot; der Kalender heißt in Monat und Woche einheitlich „Heute“.

### Geändert – Mac: Die Desktop-Hülle ist jetzt die Mac-App (P3 Umstellung)

- **Die Mac-App ist ab jetzt die Desktop-Hülle** (Ziel `SagaShell`, Web-Oberfläche im `WKWebView`) – Entscheidung des
  Maintainers. Sie trägt dieselbe App-ID, App-Gruppe und Link-Schemata (`saga://`, `hlidskjalf://`) wie bisher die
  native Mac-App und heißt wieder „Saga“. Damit gehen Anmeldung (Geräte-Schlüssel im Schlüsselbund), Widgets auf dem
  Schreibtisch, das Teilen-Menü und Mitteilungen ohne Neuanmeldung über; Sparkle aktualisiert bestehende DMG-Installationen
  auf die Hülle. Beim ersten Start nach der Umstellung erklärt ein Hinweis einmal, was neu ist (verschlüsselte Chats
  bestätigen den Mac einmal neu).
- **Der native SwiftUI-Mac-Teil ist eingefroren:** Das Ziel `Hlidskjalf` baut nur noch iPhone/iPad, `HlidskjalfWidget`
  nur iOS, `HlidskjalfShareMac` hängt an nichts mehr. Der Code bleibt im Repo und kann wieder aufgenommen werden.
  iPhone, iPad und Android bleiben nativ.
- `build-dmg.sh` (und damit die DMG der CI) sowie `build-install.sh` bauen das Scheme `SagaShell` als `Saga.app`.
- App-Einstellungen: neuer Schalter „Automatisch nach Updates suchen“ (nur in DMG-Builds mit Selbst-Update).
- Eine Test-Hülle neben einer anderen Mac-App bleibt möglich (`SAGA_SHELL_*` in `Config/Local.xcconfig`, siehe
  `Config/Base.xcconfig`). Die letzte DMG der nativen Mac-App bleibt im bisherigen Release als Rückfall.

### Neu – Mac: Desktop-Hülle „Saga Web“ (Vorabversion mit Test-ID, P2 Etappe 1)

- Neues macOS-Ziel `SagaShell`: die Web-Oberfläche des eigenen Saga-Servers in einem `WKWebView` – soll die native
  Mac-App ablösen (Entscheidung des Maintainers; iPhone, iPad und Android bleiben nativ). Vorerst mit eigener App-ID
  (`…webshell`), eigener App-Gruppe und Link-Schema `saga-test://` neben der bisherigen Mac-App.
- Anmeldung im Browser (PKCE, `/app/exchange`), Geräte-Schlüssel im Schlüsselbund, Sitzung per `/app/resume` in den
  Cookie-Speicher der Web-Ansicht; abgelaufene Sitzung wird still erneuert, Abmelden im Web oder im Menü löscht Schlüssel
  und alle Website-Daten.
- Brücke zum Web nach `docs/APP-API-HOST.md` (Server-Repo): Dock-Zahl, Widgets anstoßen, Links im Systembrowser,
  App-Einstellungen, App-Schlüssel übernehmen. Downloads in „Downloads“, Öffnen-Dialog, Kamera/Mikrofon nur für den
  eigenen Server, lokale Offline-Seite mit „Erneut versuchen“, Deep-Links wie in den Apps.
- Menü: ⌘, öffnet die Einstellungen im Web, ⌥⌘, die App-Einstellungen (Server, Konto, Version, Web-Inspektor),
  ⌘R, Zoom; Kürzel des Webs (⌘K, ⌘/ …) bleiben frei.

### Neu – Mac: Desktop-Hülle mit Widgets, Teilen, Mitteilungen, Menüleiste, Spotlight und Updates (P2 Etappe 2)

- **Widgets und Teilen:** eigene Erweiterungen der Hülle (`SagaShellWidget`, `SagaShellShareMac`) mit demselben Code
  wie die der Mac-App, aber App-ID und App-Gruppe der Hülle. Nach der Anmeldung liegen Server und App-Schlüssel in der
  Gruppe; „Widgets anstoßen“ aus dem Web wirkt jetzt. Links aus den Widgets öffnen die Hülle (Schema aus der Info.plist,
  `SagaLinkScheme`; die Widgets der Mac-App bleiben bei `hlidskjalf://`).
- **Neuer Datenbank-Eintrag aus dem Widget („+“):** legt die Hülle selbst an – mit den Vorgaben aus den Filtern der
  Ansicht wie die App – und öffnet ihn. Ohne das Geheimnis der eigenen Widgets (`k`) erst nach Rückfrage; ebenso
  `saga://new?parent=…` (neue Unterseite).
- **Mitteilungen über APNs:** Schalter „Mitteilungen auf diesem Mac“ in den App-Einstellungen (die System-Rückfrage
  kommt erst auf Klick), Abo an die Geräte-Anmeldung der Hülle gebunden, bei jedem Start erneuert, ältere Abos
  desselben Geräts werden entfernt. Klick auf eine Mitteilung öffnet ihr Ziel (`notificationClick`). Klingelnde Anrufe
  lassen das Dock springen. Braucht wie die Mac-App ein Bereitstellungsprofil (`SAGA_MAC_PUSH_SUFFIX = -push`,
  `Shell/Shell-push.entitlements`). **Erst ab der Umstellung (P3) wirksam:** der Server sendet APNs mit der App-ID der
  Saga-App als Topic; solange die Hülle ihre Test-ID trägt, lehnt Apple die Zustellung ab und der Server räumt das Abo
  wieder ab.
- **Schnellerfassung in der Menüleiste:** Aufgabe (mit Fälligkeit) oder Notiz in den Eingang, über den App-Schlüssel.
- **Spotlight:** eigene Seiten und Datenbanken in der Systemsuche (über `/api/app/pages`, höchstens alle 10 Minuten
  abgeglichen); ein Treffer öffnet die Seite. Abmelden leert den Index.
- **Kopplung per QR-Code** (`saga://pair`, `…/app/pair?c=…`): immer mit Rückfrage, Zielserver und Hinweis, wenn eine
  bestehende Anmeldung beendet wird.
- **Selbst-Update über Sparkle:** „Nach Updates suchen …“ im App-Menü; aktiv, sobald das Bauskript Appcast und
  Schlüssel einträgt (Umstellung P3).

### Neu – Chat-Medien: Bildergalerie mit Blättern und Zoom, Vorschaubild im Antwort-Zitat, Bilder in Fotos/Galerie sichern, Weiterleiten im Nachrichtenmenü (iOS/Mac, Android, Linux, Web)

- **Bildergalerie:** Ein angetipptes Bild öffnet alle geladenen Bilder des Chats in Verlaufsreihenfolge, beginnend beim
  angetippten; seitlich wischen blättert, unten steht „n / m“, Zoomen geht weiter je Bild (gezoomt wird nicht
  geblättert). iOS: nach unten wischen schließt (nicht im Zoom); Mac: Pfeiltasten ← → und Knöpfe am Rand.
  Android: eigene Bildansicht in der App statt einer fremden Galerie-App (zwei Finger, Doppeltippen, wischen). Linux:
  Strg+Mausrad/zwei Finger, Doppelklick einpassen/100 %, Pfeiltasten; GIFs laufen. Web: Mausrad, Spreizen, Ziehen,
  Pfeiltasten und Wischen.
- **Antwort-Zitat mit Vorschaubild:** in der Blase und in der Leiste über dem Eingabefeld ein kleines Vorschaubild
  (Bild bzw. Video-Poster, nie das Video selbst); ohne Text steht „Foto“, „Video“, „Sprachnachricht“ oder der
  Dateiname – bisher war die Leiste bei reinen Bildern leer.
- **Bilder sichern:** in der Bildansicht und im Menü einer Bildnachricht. iOS „In Fotos sichern“ (nur Hinzufügen, wie
  bei Videos), Mac „Sichern unter …“, Android „In Galerie speichern“ (Bilder/Saga). Linux und Web zusätzlich
  „Bild kopieren“ in die Zwischenablage; Web außerdem „Teilen“, wo der Browser das kann.
- **Weiterleiten im Nachrichtenmenü** (langes Drücken bzw. Rechtsklick): derselbe Ablauf wie in der Mehrfachauswahl,
  mit dieser einen Nachricht. Videos werden jetzt mit weitergeleitet (neu hochgeladen über den Video-Weg) statt nur
  als Hinweis „[Anhang nicht weitergeleitet]“ (iOS/Mac); Sprachnachrichten bleiben dort ein Hinweis. Linux und Web
  leiten auch große Dateien (saga-file/v2) und Sprachnachrichten weiter; Web bis 100 MB. Android leitet große
  Dateien noch nicht weiter (Hinweis wie bisher).
- iOS: Der Text der Fotos-Berechtigung nennt jetzt Bilder und Videos.

### Behoben – Reagieren auf Bilder, Videos und Dateien; Zoomen in Bildern (iOS/Mac, Android)

- Langes Drücken auf ein Bild, Video oder eine Datei im Chat öffnete die Reaktionsleiste nicht (nur auf Text): Die
  Anhänge waren Knöpfe, die den langen Druck geschluckt haben. Jetzt: kurz tippen öffnet, lange drücken zeigt
  Reaktionen und Aktionen der Nachricht (Android: beim Video steht „Speichern“ dort mit drin).
- iOS/Mac: Bildansicht mit Zoomen – zwei Finger bzw. Trackpad (bis 6-fach), verschieben, Doppeltippen 2,5-fach/zurück.
  Android: siehe Bildergalerie oben.

### Behoben – Mitteilungen aus dem Chat (iOS/Mac, Android)

- Im offenen Chat kamen für jede neue Nachricht dieses Chats trotzdem Banner und Ton. Jetzt nicht mehr, solange die
  App vorne ist; Nachrichten anderer Chats melden sich weiter.
- iOS/Mac: Antippen einer Chat-Mitteilung öffnete den Chat oft nicht – die App setzte den Chat nach festen 350 ms,
  bevor die Chat-Liste geladen war, oder ein anderer Chat war schon offen. Jetzt merkt sich die App den Chat und die
  Liste öffnet ihn, sobald sie bereit ist (ein offener anderer Chat wird vorher geschlossen); die Glocken-Liste geht zu.

### iOS/Mac: große Dateien im Chat

- **Jede Datei** über der v1-Grenze geht jetzt im Format saga-file/v2 (fortsetzbarer Upload in Teilen, wie Videos;
  ohne Poster/Verkleinern), bis `video_max` (Standard 500 MB). Darüber: „… ist zu groß (höchstens N MB)“. Server ohne
  `file2` bzw. Gegenstelle ohne `big_files`: wie bisher nur v1.
- **v1-Grenze** = `file_max`, in Chats über Servergrenzen höchstens 10 MiB (gilt auch für Videos).
- Große Dateien werden koordiniert in den App-Ordner kopiert, nie ganz in den Speicher geladen; Fortschritt über dem
  Eingabefeld wie bei Videos. Leere Dateien werden weiter abgelehnt.
- **Empfang:** v2-Anhänge ohne Video (auch große Bilder) öffnen per Antippen (QuickLook) und lassen sich teilen; sie
  werden blockweise in eine temporäre Datei entschlüsselt. Weiterleiten großer Dateien ebenfalls als Strom.

### Android: große Dateien im Chat

- Dateien über der v1-Grenze (`file_max`) gehen wie Videos im Hintergrund per saga-file/v2 (Upload in Teilen,
  fortsetzbar, Fortschritt und Abbrechen in der Senden-Leiste, Dateisymbol) – bis `video_max`, darüber „Datei zu groß
  (max. N MB)“. Große Dateien werden nie ganz in den Speicher gelesen; leere Dateien weiterhin abgelehnt.
- Chats über Servergrenzen: v1 höchstens 10 MiB (Server des Gegenübers), auch für Videos; ohne `big_files` nur v1.
  Server ohne `file2`: wie bisher. Große Bilder per v2 erscheinen als Datei (ohne Vorschau).

### Linux: große Dateien im Chat

- Dateien über der v1-Grenze gehen jetzt wie große Videos als **saga-file/v2** (blockweise vom Pfad, fortsetzbar, nie
  ganz im Speicher) – bis `video_max`, darüber ein Hinweis. Fortschritt und „Hochladen abbrechen“ in der Senden-Leiste.
- v1-Grenze: `file_max`, in Chats über Servergrenzen höchstens 10 MiB (auch für Videos). Gegenüber ohne große Anhänge
  (`big_files: false`) oder Server ohne `limits.file2`: wie bisher nur v1. Test `test_chatfiles.py`, `test_video.py`.

### Linux: Live-Lämpchen, Datenbanken live, Chat-Dateien öffnen

- **Live-Lämpchen** in der Kopfleiste der Seitenleiste: grün, solange der Live-Kanal steht, rot bei gespeichertem Stand
  (Tooltip und Bedienungshilfen mit Text; ohne Live-Kanal am Server ausgeblendet).
- Datenbanken (Seite und eingebetteter Block) laden bei `db.rows` (Server ab 2.5) und nach dem Wiederverbinden nach.
- **Chat-Anhänge öffnen:** Klick öffnet die Datei (bisher nur Speichern). Sie wird dafür in einen privaten Ordner
  entschlüsselt (`$XDG_RUNTIME_DIR/saga-chat`, nur für dich lesbar, nach 10 Minuten gelöscht). Dokumente, Bilder und
  Medien öffnen direkt, alles andere (Skripte, Programme, Archive, SVG …) nur mit Rückfrage „Öffnen mit“. Speichern über
  den Knopf daneben.
- Leere Dateien (0 Byte) werden nicht angehängt, sondern gemeldet; leere Anhänge zeigen „leere Datei“. Test
  `test_chatfiles.py`.

### Android: Live-Lämpchen, Datenbanken live, leere Anhänge

- **Live-Lämpchen** oben links wie auf iOS/Mac: grün, solange der Live-Kanal steht, rot bei gespeichertem Stand (nur
  Anzeige, für Bedienungshilfen mit Text).
- Datenbanken (Seite und eingebetteter Block) laden auch bei `db.rows` (Server ab 2.5: Einträge anderswo geändert)
  und nach dem Wiederverbinden des Live-Kanals nach. Test `LiveDbTest`.
- Leere Dateien (0 Byte) werden nicht mehr als Anhang gesendet, sondern mit Hinweis abgelehnt; leere Anhänge zeigen
  „leere Datei“.

### Behoben – iOS/Mac: Dateien im Chat ließen sich nicht öffnen, Anhänge aus iCloud kamen leer an

- Ein Datei-Anhang (PDF, Office, Text …) ließ sich nur laden und teilen. Antippen öffnet ihn jetzt in der Vorschau
  (QuickLook); noch nicht geladene Anhänge werden dabei zuerst geladen.
- Dateien aus „Dateien“/iCloud Drive, die noch nicht auf dem Gerät lagen, wurden leer (0 Byte) verschlüsselt und
  gesendet. Sie werden jetzt koordiniert gelesen (das System lädt sie zuerst); leere oder unlesbare Dateien werden nicht
  angehängt, sondern mit Hinweis gemeldet. Leere Anhänge zeigen „leere Datei“.

### Behoben – iOS/Mac: eingebettete Datenbanken zeigten einen alten Stand

- Ein Datenbank-Block auf einer Seite zeigte tagelang den gespeicherten Stand: Wurde die Seite beim Öffnen neu
  aufgebaut, brach die Anfrage nach den Einträgen ab, bevor sie den Server erreichte – still, ohne Hinweis. Das Laden
  gehört jetzt dem Block selbst und läuft zu Ende; Änderungen währenddessen lösen gleich einen zweiten Durchgang aus.
- Neu geladen wird außerdem beim **Herunterziehen** der Seite, beim **Zurückkehren in die App**, wenn der Live-Kanal
  **wieder verbunden** ist, und **live**, sobald sich Einträge der Datenbank anderswo ändern (Ereignis `db.rows`, Server
  ab 2.5; ältere Server: wie bisher nur mit offener Datenbank-Seite).
- Schlägt das Nachladen fehl, steht am Block „Gespeicherter Stand – nicht aktuell“.

### Neu – iOS/Mac: Live-Lämpchen

- Kleiner Punkt oben links: **grün**, solange der Live-Kanal steht und der Server antwortet (Inhalte kommen frisch),
  **rot**, wenn die App gespeicherte Stände zeigt. Auf dem Mac zeigt Antippen kurz den Satz dazu.

### Sicherheit – Härtung nach Pentest Runde 2 (Android, iOS/Mac, Linux)

- **Android – Linkvorschau:** Das Vorschaubild über dem Eingabefeld wird nur noch verkleinert dekodiert (längste Seite
  höchstens 1024 px, erst die Maße, dann `inSampleSize`; Speicherfehler abgefangen). Ein riesiges Bild einer fremden Seite
  (z. B. 20000 × 20000 px) ließ die App sonst beim Zeichnen abstürzen. Gemeinsame Hilfsfunktion für Chat-Vorschaubilder.
- **Android – Links:** Links aus Nachrichten, Linkvorschauen, dem LINKS-Tab und KI-Antworten öffnen nur noch `http`,
  `https` und `mailto` im Standard-Programm. Andere Schemata (`tel:`, `geo:`, `market:`, `saga://pair` …) werden nicht
  geöffnet, sondern mit Hinweis in die Zwischenablage kopiert. Ausnahme: „Link öffnen“ an einer Datenbank-Zelle vom Typ
  Telefon wählt die Nummer weiter (`tel:` nur aus Ziffern und `+`).
- **iOS/Mac – Links:** Linkvorschau-Karten und Links im Text geben nur `http`, `https` und `mailto` an das System weiter;
  eigene Ziele (Seiten, Chat-Notizen) laufen wie bisher über die App, alles andere wird verworfen.
- **iOS/Mac – Linkvorschau:** Bild mit Maß-Deckel (höchstens 1024 px, `CGImageSource`-Thumbnail), unplausible Maßangaben
  des Servers werden verworfen; das mitgeschickte Vorschaubild wird selbst verkleinert und neu kodiert.
- **Anrufe (Android, iOS/Mac):** STUN/TURN-Adressen aus der Serverantwort und die TURN-Adresse eines Knotens werden geprüft:
  nur `stun:`/`stuns:`/`turn:`/`turns:` in strenger Form, nie Loopback, Link-Local, unspezifizierte oder Multicast-Adressen.
  Private Adressen (10/8, 172.16/12, 192.168/16, 100.64/10, fc00::/7, `.local` …) nur, wenn der Saga-Server selbst im
  lokalen Netz liegt (private Adresse bzw. Name, der privat auflöst) – der Betrieb im Heimnetz mit eigenem TURN geht weiter.
- **Linux:** zu tief verschachtelte Serverantworten gelten als unlesbar (statt Absturz der Anfrage), Seiten-/Chat-Links mit
  mehr als 18 Ziffern werden ignoriert, kaputte Einträge der Anrufleiste übersprungen.

### Neu – iOS/Mac: Kurzbefehl „Aufgabe anlegen“ mit Ziel (nur mit Saga-Server, der `capsrc1` meldet)

- Optionaler Parameter **Ziel**: Inbox oder eine Aufgabenquelle mit Bearbeiten-Recht; ohne Angabe gilt das zuletzt
  gewählte Ziel. Läuft über den App-Schlüssel (`POST /api/app/capture` mit `src`), auch ohne geöffnete App.
- Ältere Server: nur Inbox wie bisher (kein `src`). Quelle weg oder nur Lesen (`403`/`404`/`400`): verständliche Meldung
  im Kurzbefehl, das gemerkte Ziel fällt auf Inbox zurück.
- Android und Linux legen Aufgaben mit Ziel weiter über die Sitzung an (`tasksrc1`), keine Änderung nötig.

### Neu – iOS/Mac: Fehlerberichte und „Diagnose senden“ (nur mit Saga-Server, der `clientlog1` meldet)
- **Absturzberichte:** stürzt die App ab (nicht abgefangene Ausnahme oder Signal), schreibt sie eine kurze Notiz
  (Signal bzw. Ausnahmeart, Stack nur als Modul, Symbol und Offset – keine Pfade, kein Speicherabbild) und sendet sie beim
  nächsten Start an den eigenen Server.
- **Fehler an zentralen Stellen** (Server-Fehler 5xx und unlesbare Antworten der API – Endpunkt nur als Muster wie
  `/api/notes/:id` –, Speichern abgelehnt, Anruf kam nicht zustande) werden gesammelt, gleiche gezählt, höchstens ein
  Bericht je 30 s. Nie Inhalte, Titel, Namen oder Adressen; Texte werden vor dem Senden bereinigt.
- **Einstellungen → Info → Hilfe → „Diagnose senden“:** schickt die letzten 200 Ereignisse (Statuscodes je Endpunkt-Muster,
  Speichern ok/Konflikt/offline, grobe Ansichtswechsel, Live-Kanal-Status) mit optionalem Freitext und zeigt die Kennung
  `D-XXXXX` zum Kopieren. Ohne das Server-Feature ausgegraut mit Hinweis; dann wird auch nichts gesendet.

### Neu – Android: Fehlerberichte und „Diagnose senden“ (nur mit Saga-Server, der `clientlog1` meldet)
- **Abstürze** werden als kurze, bereinigte Notiz im App-Speicher vermerkt und beim nächsten Start in einem Bericht an
  den eigenen Server geschickt; „App reagiert nicht“ (ANR) und native Abbrüche ab Android 11 nur mit Grund und Zeit.
  Fehler an zentralen Stellen (Serverfehler 5xx und unlesbare Antworten, Speichern im Editor, Anruf-Aufbau) gehen
  gesammelt hinaus – höchstens ein Bericht je 30 s. Nie Inhalte, Titel, Namen oder Adressen; Endpunkte nur als Muster.
- **Einstellungen → Info → Hilfe → „Diagnose senden“:** die letzten 200 Ereignisse (Statuscodes je Endpunkt-Muster,
  Ansichtswechsel, Live-Verbindung, Speichern) und optional eine eigene Beschreibung; die Kennung `D-XXXXX` lässt sich
  kopieren. Ohne Unterstützung des Servers ausgegraut.
- **Bereinigung robust:** sehr lange Fehlertexte (z. B. „a.a.a…“, „1.1.1…“) brachten die App beim Melden zum Absturz
  (StackOverflowError in den Regeln); jetzt in linearer Zeit, Eingabe vor den Regeln höchstens 1000 Zeichen, im Fehlerfall
  nur Platzhalter bzw. Klasse – nie der Text.

### Neu – Linux: Live mitschreiben (Stufe 2; nur mit Saga-Server, der `live1` meldet – Admin-Schalter „Gleichzeitig bearbeiten live“)
- **Seiten live bearbeiten** über `WS /api/collab` gleichzeitig mit dem Web-Editor (Tiptap) und anderen Linux-Apps:
  Eingaben gehen sofort hinaus (genau an der Schreibmarke), fremde erscheinen ohne Neuladen – im eigenen Absatz an Ort
  und Stelle, die Schreibmarke bleibt. Dasselbe Dokumentmodell wie Server und Web (Schema `saga-pm` v2, gemeinsame
  Testvektoren). Text, Formatierung, Listen, Tabellen, Blöcke einfügen/löschen/verschieben; Karten und andere Blöcke,
  die die App nur anzeigt, bleiben unverändert. Im Live-Modus speichert die App den Inhalt nicht mehr per PATCH.
- **Wer wo schreibt:** andere Personen sieht man am Block (farbiger Rand + Anzeigename, wie bisher bei der Anwesenheit).
- **Rückgängig (Strg+Z / Strg+Umschalt+Z)** nimmt nur eigene Änderungen zurück, auch Struktur (Block gelöscht, verschoben).
- **Japanisch/Thai/… (IME):** fremde Änderungen warten, solange eine Eingabe noch komponiert wird; gesendet wird erst das
  fertige Wort.
- **Sicher:** Rolle Lesen/Kommentieren, gesperrte Seite oder entzogene Rechte → nur lesen, die App sendet nichts. Andere
  Editor-Version (Schema) → Hinweis „neu laden“, nur lesen, nichts wird gesendet (auch keine Lade-Änderungen). Abgelehnte
  Änderung → Stand vom Server, unabhängige eigene Eingaben bleiben; mehrfach → Rückfall.
- **Rückfall auf Stufe 1** (Zusammenführen per PATCH wie bisher) ohne Verlust: Schalter aus, Verbindung länger weg,
  Server ohne `live1`, Seiten anderer Server, Altformen (alter Toggle, Kopie eines synchronisierten Blocks). Kurze
  Unterbrechungen (Neustart des Servers) überbrückt die App und reicht das Fehlende nach.
- **Abhängigkeit:** pycrdt 0.14.8 (MIT, wie der Server) – im Flatpak enthalten (mit anyio, idna, typing_extensions), im
  RPM nur empfohlen (Fedora/EPEL haben kein Paket; ohne pycrdt bleibt die App bei Stufe 1). WebSocket ohne weitere
  Bibliothek. Lizenzhinweis in Einstellungen → Info.

### Neu – Linux: Fehlerberichte und „Diagnose senden“ (nur mit Saga-Server, der `clientlog1` meldet)
- **Programmfehler** (nicht abgefangene Ausnahmen, auch in Hintergrund-Threads und Rückrufen) sowie Server-Fehler 5xx,
  unlesbare Antworten (Endpunkt nur als Muster wie `/api/notes/:id`) und abgelehntes Speichern werden bereinigt gesammelt,
  gleiche gezählt, höchstens ein Bericht je 30 s. Stack nur als Datei:Zeile und Modul.Funktion, ohne Pfade.
- **Harte Abbrüche** (Absturz des Prozesses, Ausnahme beim Beenden): kurze Notiz im Zustandsordner der App, beim
  nächsten Start als ein Bericht an den eigenen Server; ohne das Server-Feature wird sie verworfen.
- **Einstellungen → Info → Hilfe → „Diagnose senden“:** letzte 200 Ereignisse (Statuscodes, Speichern, grobe Ansicht,
  Live-Kanal) mit optionalem Freitext; die Kennung `D-XXXXX` wird angezeigt und lässt sich kopieren. Ohne Feature
  ausgegraut mit Hinweis.
- **Bereinigung (Linux und iOS/Mac):** Rechnernamen mit beliebiger Endung (z. B. `.family`, `.fritz.box`, `.home.arpa`) werden
  wie unter Android zu `<host>`, auch im Freitext; Programmbezeichner, Code-Dateien und Versionen bleiben lesbar.

### Geändert – Anrufe über Knoten: ruhigere Qualitätsanzeige, Wärme, Diagnose (iOS/Mac und Android)
- **Empfangsqualität** (Punkt an der Weg-Anzeige, jetzt so beschriftet und vorgelesen): bewertet über die letzten 30 s
  statt 3 s; Rot erst nach zwei schlechten Messungen in Folge, zurück zu Grün nach zwei guten. Schwellen unverändert
  (RTT > 400 ms, Verlust > 8 %, > 3 Einfrierer/min). Ein einzelnes Ruckeln färbt den Punkt nicht mehr sofort rot.
- **Android drosselt bei Wärme später und ohne Pendeln:** erst ab Wärmestufe „schwer“ (`THERMAL_STATUS_SEVERE`, wie iOS
  „ernst“) statt schon ab „mäßig“; einmal heiß bleibt die Drosselung mindestens 60 s und endet erst nach 60 s am Stück
  darunter. Vorher wechselte das Handy alle paar Sekunden zwischen voller Qualität und „nur mittlere Schicht, 15 fps“ –
  bei den anderen ruckelte das Bild mit Artefakten. iOS/Mac bekommt dieselbe 60-s-Hysterese.
- **Anruf-Diagnose an den eigenen Server** (nur mit Saga-Server, der `calldiag1` meldet): alle 30 s und beim Auflegen
  Bildrate, Höhe, Bitrate, Verluste, NACK/PLI, Einfrierer, RTT und Kodierer-Grenze je Bildschicht bzw. empfangener Quelle
  sowie Ereignisse (Schichtwechsel, Wärme, Knoten-/Wegwechsel, Qualitätsanzeige) – ohne Namen und Adressen, Quellen nur als
  Kürzel. Auch für Direktanrufe. Fehler werden still ignoriert.

### Neu – iOS/Mac: Chat-Standard (Saga-Server 2.5; je Funktion nur, wenn der Server sie meldet)
- **Seiten-Chats:** Mitglieder hinzufügen teilt die Seite (Rolle Lesen/Kommentieren/Bearbeiten), Entfernen entzieht die
  Freigabe; über Gruppe/übergeordnete Seite ausgegraut mit Begründung.
- **Gruppen:** Gruppenbild und Beschreibung (verschlüsselt), „Nur Admins schreiben/ändern Infos“, angeheftete Nachrichten
  (Leiste oben), „Löschen (Admin)“ mit Hinweis „Von einem Admin gelöscht“, Personen sperren (Sperrliste in den
  Einstellungen, Nachrichten gesperrter Personen eingeklappt), Nachrichten melden.
- **Chatliste:** Stummschalten für 1 Stunde/8 Stunden/1 Woche/immer, Mitteilungen Alle/Nur Erwähnungen/Keine, Chats
  anheften, als ungelesen markieren, Gruppen-/Seiten-Chats ausblenden („Ausgeblendet (n)“), Hinweis „Entwurf“.
- **Nachrichten:** @-Erwähnungen von Mitgliedern, Formatierung (*fett*, _kursiv_, ~durch~, `Code`, Listen, Zitate),
  Linkvorschau (abschaltbar), „Medien und Dateien“; Entwürfe bleiben je Chat auf dem Gerät; Kamera direkt im Chat (iPhone/iPad).

### Neu – iOS/Mac: Gruppeninfo und Kontakte (Saga-Server 2.5, `chatadm1`/`contacts1`)
- **Gruppeninfo:** Tipp auf den Chat-Kopf (Mac: Info-Knopf) bzw. „Gruppeninfo …“ im Menü statt „Mitglieder“ – Name
  bearbeitbar, Mitglieder mit „Du“/„Admin“ und Handle, Admin vergeben/entziehen, entfernen, stummschalten, archivieren,
  verlassen; Gruppen- und Seiten-Chats nur lesend; Systemzeile „… hat … zum Admin gemacht.“
- **Kontakte:** ohne Eingabe in „Neue Unterhaltung“ und „Mitglied hinzufügen“ (zuletzt zuerst, nicht erreichbare
  ausgegraut); Wischen bzw. Kontextmenü „Aus Kontakten entfernen“, auch live von anderen Geräten.

### Neu – Android: Chat-Standard (Saga-Server 2.5; je Funktion nur mit passendem Feature, sonst wie bisher)
- **Seiten-Chats:** „Mitglied hinzufügen“ nach Recht (teilt die Seite, Rolle Lesen/Kommentieren/Bearbeiten), „Aus Chat
  entfernen“ nur bei direkter Freigabe, sonst ausgegraut mit Grund; Hinweise wie im Web.
- **Gruppen:** Gruppenbild (quadratisch, verschlüsselt) in Liste, Kopf und Gruppeninfo, Beschreibung, Schalter „Nur Admins
  dürfen Nachrichten senden“ / „… Name, Bild und Beschreibung ändern“, Hinweis statt Eingabefeld; Nachrichten anheften
  (Leiste oben), „Löschen (Admin)“ mit Hinweis „Von einem Admin gelöscht“, Personen sperren (Gruppeninfo, Nachricht,
  Direkt-Chat; Liste in Einstellungen → Chat), Nachrichten gesperrter Personen eingeklappt, „Melden …“ mit Grund.
- **Alltag:** Stummschalten 1 h / 8 h / 1 Woche / Immer und „Mitteilungen: Alle / Nur Erwähnungen / Keine“, Chats
  anheften, als ungelesen markieren, Gruppen-/Seiten-Chats ausblenden („Ausgeblendet (n)“ am Listenende).
- **Nachrichten:** @-Erwähnungen von Mitgliedern, Formatierung (`*fett*`, `_kursiv_`, `~durch~`, Code, Liste, Zitat –
  ohne HTML), Linkvorschau beim Tippen (abschaltbar), „Medien, Dateien, Links“, Kamera (Foto/Video) im Anhang-Menü,
  Name bei „Neue Gruppe“.

### Neu – Android: Gruppeninfo und Kontakte (Saga-Server 2.5)
- **Gruppeninfo** (Tipp auf den Chat-Kopf bzw. „Gruppeninfo …“): Name, Mitglieder mit „Admin“/„Du“ und Handle, Admins
  vergeben/entziehen, Mitglieder hinzufügen/entfernen, Stummschalten, Archivieren, Verlassen; Systemzeile bei Admin-Wechsel.
  **Kontakte** in „Neue Unterhaltung“ und „Mitglied hinzufügen“ (zuletzt zuerst, nicht erreichbare ausgegraut, Wischen = „Aus Kontakten entfernen“).

### Geändert – Mac/iPad: ruhigere Schreibfläche („Notion-Gefühl“, Quick Wins)
- **Mac-Schreibfläche:** Seitentext 16 pt statt 13 pt, Titel 35 pt, Überschriften 26/21/18 pt, Zeilenabstand +3 pt
  und mehr Luft über Überschriften; die Größen folgen Dynamic Type bzw. „Kleiner Text“ der Seite.
  **iPad** (normale Breite): mehr Abstand zwischen Blöcken und breiterer Rand. iPhone unverändert.
- **Seitenleiste Mac/iPad:** „Heute“ als eine Zeile mit Zähler, darunter Favoriten und der Seitenbaum;
  **oben fest** (wie Notion, nicht einklappbar) stehen Heute, Chats, Aufgaben und Termine; nur Dienste und Graph liegen
  unten im einklappbaren Abschnitt „Mehr“. iPad nutzt den Seitenleisten-Stil statt gruppierter Liste.
- **Tastenkürzel:** ⌘N = Neue Seite (vorher ⌥⌘N), ⇧⌘N = Neues Fenster (Mac), ⌘\ = Seitenleiste ein-/ausblenden.
- **Block-Griffe:** Symbol `⋮⋮` statt `≡` (wie im Web), senkrecht auf der ersten Textzeile; auf dem iPad erscheinen
  die Griffe beim Zeigen mit Trackpad oder Maus (oberste Ebene).

### Neu – iOS/Mac: Gleichzeitig bearbeiten, Aufgabenquellen, Editor (Saga-Server 2.5, App-Runde Etappe 2)
- **Zusammenführen statt Konfliktdialog:** Speichern mit `merge: 1`; eine zusammengeführte Antwort wird blockweise
  übernommen (Fokus bleibt im eigenen Block), wurde inzwischen weitergeschrieben, folgt das nächste Speichern mit
  `base: "sent"`. Fremde Änderungen kommen still über `?since=` (nur geänderte Blöcke) – kein „Neu laden“ mehr.
  Offline-Entwürfe werden mit ihrer Revision zusammengeführt. **Konfliktblock** mit gelbem Rand: „Fassung von …“ –
  Übernehmen/Verwerfen. Dezenter Hinweis bei `restored`/`lost` (mit Weg zu den Versionen). Seiten anderer Server nur,
  wenn deren Server `merge1` kann; sonst und bei älteren Servern der bisherige Dialog. Kopf `X-Saga-Caps: merge1`.
- **Anwesenheit je Block:** der fokussierte Block wird mitgemeldet (höchstens 1×/s); Blöcke, die jemand anderes
  bearbeitet, bekommen einen farbigen Rand links und „{Name} bearbeitet“ (nur Hinweis).
- **Aufgabenquellen** (`tasksrc1`): Aufgabenliste, „Heute“ und Seitenleisten-Zähler zeigen Inbox und abonnierte
  Datenbank-Zeilen in der Reihenfolge des Servers – mit Quelle, Datum/Uhrzeit/Zeitraum, Priorität und Zugewiesenen
  (Namen aus `people`); nur lesbare Zeilen mit ausgegrautem Haken. Abhaken mit „Rückgängig“ (stellt den Wert davor
  wieder her, z. B. „Läuft“), neue Aufgabe mit Ziel (Inbox oder Quelle), „Aufgabenquellen …“ (alle/mir zugewiesene,
  Abo entfernen), im Datenbank-Menü „Als Aufgabenquelle verwenden …“ (ohne Zuordnung: Hinweis aufs Web).
  **Offline-Warteschlange** je Eintrag (letzte Aktion gewinnt, 403/404/400 verwerfen, danach neu laden).
  Widgets „Heute“ und Sperrbildschirm lesen `/api/app/today?sources=1` und haken Zeilen direkt im Widget ab.
  Einstellungen: **Tägliche Zusammenfassung** (`taskdue1`) mit Uhrzeit; Mitteilungs-Kategorie „Aufgaben“.
- **Inline-Formen bearbeiten** (`inline2`): Text- und Hintergrundfarbe der Auswahl aus der Palette setzen/entfernen
  (Leiste bzw. Menü „Format“), Inline-Mathe (Quelltext bleibt bearbeitbar), alle Formen des Inline-Vertrags bleiben
  zeichengenau erhalten (geprüft gegen `editor_inline.json` und die Texte aus `merge.json`). Absätze mit Farben,
  Erwähnungen oder Mathe sind nicht mehr gesperrt; nur noch unbekannte Formen → „im Web bearbeiten“.
  Kopf `X-Saga-Caps: inline2,cols6,merge1,sync1` (5–6 Spalten waren schon bearbeitbar).
- **Erwähnungen** (`mention1`): „@“ bzw. „Format → Person erwähnen …“ schlägt Personen mit Zugriff vor; Personen
  ohne Zugriff (Teilen-Suche) nach „Seite teilen und erwähnen?“. Anzeige mit aktuellem Namen aus `people`
  (eigenes Konto hervorgehoben, Gelöschte durchgestrichen). Kommentare zeigen `<@…>` als Chip, „@“-Knopf fügt ein.
- **Synchronisierte Blöcke bearbeiten** (`sync1`): Original und Kopien mit Rolle Bearbeiten/Eigentümer direkt in der
  Seite bearbeitbar; `synced_rev` wird übernommen, bei `stale`/`denied`/`locked` Hinweis und Neuladen. Original und
  Kopie auf derselben Seite bleiben erhalten (Server-Test, Rundreise im Logik-Test).
- **Block auf andere Seite verschieben** (`move1`): Block-Menü „Auf andere Seite verschieben …“ mit Seitensuche,
  vorher speichern, bei veralteter Revision einmal neu versuchen, 403/404/423/507 verständlich; „Rückgängig“
  schiebt zurück. Seiten anderer Server: Menüpunkt aus.
- **Zeitleiste ziehen** (iPad/Mac): Balken verschieben bzw. am rechten Rand das Ende ziehen – beide Daten in einem
  Props-PATCH, Uhrzeit bleibt, Zeitraum im Beginn wird gemeinsam geschrieben. Telefone bleiben lesend.
- **API-Tokens** (`api1`): Einstellungen → Konto listet die Tokens (Bereiche, Ablauf, zuletzt benutzt) und kann sie
  widerrufen; Anlegen weiter im Web.

### Neu – Android: Gleichzeitig bearbeiten, Aufgabenquellen, Editor-Rest (Saga-Server 2.5, App-Runde Etappe 2)
Alles nur, wenn der Server die jeweilige Fähigkeit meldet; ältere Server: wie bisher (Konfliktdialog bleibt als Rückfall).
- **Zusammenführen statt Konflikt:** Speichern mit `merge`, fremde Änderungen kommen blockweise in die offene Seite
  (auch per `?since`), ohne „Neu laden“. Überschneidungen erscheinen als **Konfliktblock** (gelber Rand, „Fassung von …
  – Übernehmen / Verwerfen“); Hinweis mit Weg zu den Versionen, wenn eine Fassung dort liegt. Offline-Entwürfe werden
  nach der Wiederverbindung zusammengeführt.
- **Anwesenheit je Block:** farbiger Rand links am Block + „{Name} bearbeitet“.
- **Aufgabenquellen:** Datenbank-Zeilen in Aufgaben und Heute (Quelle, Uhrzeit/Zeitraum, Zugewiesene), Abhaken mit
  Rückgängig auch offline (Warteschlange), neue Aufgabe mit Ziel, Quellen verwalten, „Als Aufgabenquelle verwenden“ im
  Datenbank-Menü. Widget „Heute“ mit Zeilen der Quellen (Abhaken im Widget). Tägliche Zusammenfassung in den
  Einstellungen, Push-Kategorie „Aufgaben“.
- **Editor:** Text- und Hintergrundfarbe auf Auswahl, Inline-Formeln, Personen erwähnen („@“, auch mit „Seite teilen
  und erwähnen“), Erwähnungen in Kommentaren; Absätze mit Erwähnung/Formel sind jetzt in der App bearbeitbar.
  Synchronisierte Blöcke: Kopien (mit Bearbeiten-Recht) und das Original direkt bearbeiten.
- **Blöcke auf eine andere Seite verschieben** (mit Rückgängig).
- Nicht in dieser Etappe: Zeitleiste ziehen, API-Token-Liste.

### Neu – Linux: Chat-Standard (Saga-Server 2.5, Seiten-Chat-Mitglieder, Gruppen, Alltag, Nachrichten)
- Jede Funktion nur, wenn der Server das Feature meldet (`pagechatmembers1`, `groupinfo2`, `moddel1`, `msgpin1`, `block2`,
  `report1`, `mute2`, `chatpin1`, `markunread1`, `chathide1`, `chatmention1`, `chatfmt1`, `unfurl1`, `chatmedia1`).
- **Seiten-Chats:** Personen hinzufügen teilt die Seite (Rolle Lesen/Kommentieren/Bearbeiten), Entfernen nur bei direkter
  Freigabe, sonst ausgegraut mit Grund.
- **Gruppen:** Gruppenbild und Beschreibung (verschlüsselt), Schalter „Nur Admins schreiben“/„Nur Admins ändern Infos“,
  angeheftete Nachrichten (Leiste oben), „Löschen (Admin)“ mit Hinweis im Verlauf, Sperren (Gruppeninfo, Direkt-Chat,
  Einstellungen) mit eingeklappten Nachrichten, „Melden …“.
- **Chatliste:** Stummschalten mit Dauer und Mitteilungsart, Chats anheften, als ungelesen markieren, Gruppen-/Seiten-Chats
  ausblenden (Bereich „Ausgeblendet“), Entwürfe je Chat (nur auf diesem Gerät, beim Abmelden gelöscht).
- **Nachrichten:** @-Erwähnungen, Formatierung (*fett*, _kursiv_, ~durch~, `code`, Codeblock, Liste, Zitat – sicher ohne
  Markup aus dem Text), Linkvorschau (abschaltbar), „Medien, Dateien, Links“, Mehrfachauswahl mit Weiterleiten und
  „Für mich löschen“. Tests: `tests/test_chat_standard*.py`, Gegenprobe `tests/real25std.py`.

### Neu – Linux: Gruppeninfo und Kontakte (Saga-Server 2.5, `chatadm1`/`contacts1`)
- **Gruppeninfo** (Klick auf den Chat-Kopf bzw. „Gruppeninfo …“): Name, Mitglieder mit „Du“/„Admin“ und Handle,
  Admin vergeben/entziehen, Mitglied hinzufügen/entfernen; **Kontakte** in „Neue Unterhaltung“ und „Mitglied hinzufügen“
  (Kontextmenü „Aus Kontakten entfernen“). Ältere Server: wie bisher. Tests: `tests/test_gruppeninfo_kontakte.py`.

### Neu – Linux: Gleichzeitig bearbeiten, Aufgabenquellen, Editor (Saga-Server 2.5, App-Runde Etappe 2)
Alles nur, wenn der Server die jeweilige Fähigkeit meldet; ältere Server: wie bisher (Konfliktdialog bleibt als Rückfall).
- **Zusammenführen statt Konfliktdialog:** Speichern mit `merge: 1`; die zusammengeführte Antwort wird blockweise
  übernommen (Schreibmarke bleibt im eigenen Block), wer währenddessen weiterschreibt, sendet beim nächsten Speichern
  `base: "sent"`. Änderungen anderer kommen per `?since=` (nur geänderte Blöcke) ohne „Neu laden“-Hinweis.
  **Konfliktblöcke** mit gelbem Rand: „Fassung von {name} – Übernehmen / Verwerfen“. Dezente Hinweise bei
  gleichzeitig geänderten Nicht-Text-Feldern (mit Weg zu den Versionen). Seiten anderer Server nur mit `merge1`.
- **Wer bearbeitet welchen Block:** farbiger Rand links und „{name} bearbeitet“ (nur Hinweis); die App meldet den
  eigenen Block höchstens etwa einmal pro Sekunde.
- **Aufgabenquellen:** Datenbank-Zeilen zusammen mit den eigenen Aufgaben in einer Liste (Reihenfolge vom Server), mit
  Quelle, Uhrzeit/Zeitraum, Priorität und Zugewiesenen; Abhaken mit Rückgängig (vorheriger Status bleibt), offline in
  einer Warteschlange. Neue Aufgabe direkt in eine Quelle, Quellen verwalten (alle/nur mir zugewiesen, entfernen),
  Datenbank-Menü „Als Aufgabenquelle verwenden“. **Tägliche Zusammenfassung** (Schalter + Uhrzeit) in den
  Einstellungen, Push-Kategorie „Aufgaben“.
- **Inline-Formen setzen:** Text- und Hintergrundfarbe für markierten Text (Strg+Umschalt+C), Inline-Mathe einfügen und
  bearbeiten (Strg+Umschalt+M). **Erwähnungen:** „@“ bietet Personen mit Zugriff; Personen ohne Zugriff über
  „Seite teilen und erwähnen?“. In Kommentaren erscheinen Erwähnungen als Chip, „@“ fügt sie ein.
- **Synchronisierte Blöcke bearbeiten** (Original und Kopien mit Bearbeiten-Recht im Original).
- **Blöcke auf eine andere Seite verschieben** (Blockmenü) mit Rückgängig; **Zeitleiste**: Balken verschieben und Ende
  ziehen; **API-Tokens** in den Einstellungen auflisten und widerrufen (Anlegen im Web).

### Behoben – Linux
- Zwei aufeinanderfolgende Textstellen in verschiedenen Farben wurden beim Speichern zu einer Farbe zusammengefasst.

### Neu – iOS/Mac: Datenbanken, Diagramme, Widgets und Inline-Formen (Saga-Server 2.5, App-Runde Etappe 1)
Alles nur, wenn der Server die jeweilige Fähigkeit meldet (`/api/version` → `features`); ältere Server: wie bisher.
- **Formeln und Rollups** werden angezeigt (Zahl, Text, Häkchen, Datum, Liste), Fehler als „#Fehler“ mit Erklärung;
  bearbeiten nur im Web, die App schickt berechnete Werte nie zurück und übernimmt sie nach dem Speichern sofort.
  Gruppen nach Formel (z. B. Wochentag) lesend wie der Server. Die App schickt bei `/rows` die eigene Zeitzone mit.
- **Personen und Dateien:** Personen als Chips mit Bild und Namen (nie Anmeldenamen; „Gelöschte Person“ ausgegraut),
  Auswahl über die Personensuche der Datenbank, Filter „ist mir zugewiesen“. Dateien anzeigen/öffnen, hinzufügen
  (Hochladen zur Zeile) und entfernen.
- **Status mit Gruppen:** ○/◐/● vor dem Namen, Auswahl nach Gruppen, Board nach Status-Gruppe (Ziehen setzt die erste
  Option der Gruppe), Abhaken in der Liste ohne Häkchen-Spalte über den Status.
- **Datum mit Uhrzeit und Zeitraum:** Anzeige in der Zeitzone des Betrachters („29. Okt., 14:30 – 16:00“), bearbeiten
  mit Uhrzeit/Enddatum; Uhrzeit entfernen schickt `Tag/Tag`. Kalender zeigt Uhrzeit und Zeiträume auf jedem Tag,
  Kalender-Woche (`range: week`) als Spalten (iPad/Mac) bzw. Tagesliste (iPhone).
- **Relative Datumsfilter** (gestern, nächste Woche, überfällig, in den nächsten N Tagen …) und „Status-Gruppe“ im
  Filterdialog und in der eigenen Auswertung – geprüft gegen die Testvektoren des Servers.
- **Unteraufgaben** eingerückt, „⛔ blockiert“; Kartenfarben mit Streifen oben.
- **Diagramm-Ansicht** nativ mit Swift Charts (Balken, Linie, Fläche, Kreis/Ring, Zahl, Ziellinie, kumuliert), Werte
  zusätzlich als Tabelle. **Zeitleiste** nur lesend (iPad/Mac waagrecht, iPhone Liste nach Start).
- **Widgets Etappe 2:** Wetter (mit Quellenangabe Open-Meteo), Gewohnheiten (abhaken), Anstehendes, Diagramm.
- **Inline-Formen:** Text- und Hintergrundfarben, Erwähnungen als Chip, Inline-Mathe; Absätze mit solchen Formen sind in
  der App gesperrt („im Web bearbeiten“), damit keine Formatierung verloren geht. Mathe/Mermaid als Vorschaubild
  (Hinweis „veraltet“), Quelltext bearbeitbar; synchronisierte Blöcke als Anzeige mit Sprung zum Original.
- **Spalten und Tabellen:** 5–6 Spalten mit Mindestbreite und Umbruch; einfache Tabellen mit Spaltenbreiten,
  Kopfspalte und Farben (Bearbeiten erhält alle Felder).

### Behoben – iOS/Mac: Datenerhalt
- Zwei Spalten-Blöcke zusammenführen kappte auf 4 Spalten – Spalten 5–6 gingen verloren (jetzt bis 6).
- Datei-Werte in Datenbankzeilen fehlten im Zeilenmodell (Liste/Tabelle zeigten sie nicht).

### Neu – iOS/Mac: Startseite im Konto, Eintrags-Vorlagen für Bearbeitende (Saga-Server 2.5)
- **Eigene Startseite** gilt jetzt fürs Konto (Web und alle Geräte): Seitenmenü „Als Startseite festlegen“ /
  „Startseite zurücksetzen“, beim Kaltstart öffnet die App sie. Eine bisher nur auf dem Gerät gesetzte Startseite wird
  einmalig ins Konto übernommen; ältere Server: wie bisher nur auf dem Gerät.
- **Bearbeitende** sehen die Eintrags-Vorlagen einer geteilten Datenbank („Neu ▾“, Standardvorlage bei „Neu“) und legen
  daraus an; Vorlagen verwalten bleibt dem Eigentümer.
- **Aus Vorlage angelegte Einträge** (Neu ▾, Schaltfläche mit Vorlage) starten mit leerem Titel, der Vorlagenname
  steht als Platzhalter. Wird so ein Eintrag ohne jede Änderung geschlossen, löscht die App ihn endgültig (der Server
  prüft, dass wirklich nichts geändert wurde – sonst bleibt er).

### Behoben – iOS/Mac: Galerie-Testrunde
- **iPhone/iPad: „Neue Seite“** öffnet beim normalen Tippen ein Menü (Neue Seite · Aus Vorlage …) wie Android –
  „Aus Vorlage …“ war bisher nur per langem Druck erreichbar.
- **Zahlenformate einheitlich** (Tabellen, Karten, Fußzeilen, Widgets): Euro immer mit 2 Nachkommastellen in der
  App-Sprache („48,50 €“, vorher „48,5“ ohne Einheit in Tabellenzellen), Prozent ganzzahlig („41 %“), Fortschritt über
  100 % mit echter Zahl („119 %“, Balken voll); Fortschritts-Werte im Format der Quelle, wenn der Server es mitliefert.
  Zahlenzellen zeigen beim Bearbeiten die Zahl ohne Einheit. Fußzeile in schmalen Spalten: Wert vor Beschriftung.
- **Lesen/Kommentieren:** Schaltflächen „Eintrag anlegen“ (z. B. „Neue Aufgabe“) ausgegraut mit Hinweis statt Fehler
  nach dem Tippen; Schaltflächen „Seite öffnen“ und „Saga-Aufgabe“ bleiben bedienbar (vorher alle gesperrt).
- **iPhone:** Schaltflächen-Reihen brechen um statt einzeilig waagrecht zu scrollen; Tabellen-Titelspalte breiter (kein
  Trennen mitten im Wort); zwei aufeinanderfolgende Daten auf Karten als Zeitraum („18. Juli – 25. Juli“).
- **Relationsfilter** „enthält“/„enthält nicht“ vergleicht Eintrags-IDs als Zahlen (vorher traf „enthält“ in der App
  nie) und behandelt Zeilen ohne Verknüpfung als leere Liste – wie Server und Web.

### Neu – Android: Datenbanken, Editor und Widgets auf Stand Saga-Server 2.5 (Etappe 1)
Alles nur mit Saga-Server 2.5 (`/api/version` → `features`); ältere Server: wie bisher.
- **Formeln und Rollups:** Werte je Ergebnistyp (Zahl mit Format/Balken, Text, Häkchen, Datum, Liste) in Tabelle,
  Liste, Karten und Eintrag; Laufzeitfehler als „#Fehler“ mit Erklärung; nicht bearbeitbar („Berechnet – im Web
  bearbeiten“), werden nie zurückgeschrieben. Gruppen/Board-Spalten nach Formel, Rollup oder Person (nur lesend).
- **Personen und Dateien:** Personen als Chip mit Avatar, „ich“ hervorgehoben, gelöschte ausgegraut – nie Anmeldenamen;
  Auswahl über die Personensuche der Datenbank, Filter „ist mir zugewiesen“. Dateien anzeigen/öffnen, hochladen und
  entfernen (ganze Liste wird gespeichert).
- **Status mit Gruppen:** Symbol ○ ◐ ●, Auswahl nach Gruppen geordnet, Board nach Status-Gruppen (Ziehen setzt die erste
  Option der Gruppe), Liste hakt über Status ab, Filter „Status ist …“.
- **Datum mit Uhrzeit und Zeitraum:** Anzeige in der eigenen Zeitzone, Eingabe mit Uhrzeit und Ende; Uhrzeit entfernen
  schickt `Tag/Tag`. Kalender zeigt Zeiträume auf jedem Tag und die Uhrzeit vor dem Namen; Wochenansicht (Tablet als
  Spalten, Telefon als Tagesliste). Relative Datumsfilter (gestern, nächste Woche, überfällig, in den nächsten N Tagen …).
- **Unteraufgaben:** Einrückung in der Liste, „⛔ blockiert“. **Tabellenoptionen:** fixierte Spalten, Zeilenumbruch,
  Kartenfarben auf Board/Galerie; einfache Tabelle mit Kopfspalte, Spaltenbreiten und Farben (bleiben beim Bearbeiten).
- **Diagramm-Ansicht** und **Diagramm-Widget** mit eigener Zeichnung (Balken, waagrecht, gestapelt, Linie, Fläche,
  Kreis, Ring, Zahl, Ziellinie), Werte zusätzlich als Tabelle. **Zeitleiste** nur lesend (Tablet waagrecht, Telefon
  Liste nach Start).
- **Eingebettete Datenbanken als echte Ansichten:** alle Ansichtsarten umschaltbar (eigene Ansichten des Blocks zuerst),
  Filter/Sortierung der Ansicht, Werte setzen, Board-Karten verschieben, „Als ganze Seite öffnen“.
- **Widgets:** Wetter (mit Quellenangabe), Gewohnheiten (abhaken), Anstehendes, Diagramm.
- **Editor:** Text- und Hintergrundfarben, Erwähnungen (aktueller Name), Inline-Mathe; Mathe/Mermaid als Vorschaubild
  aus dem Web (Hinweis „veraltet“), Quelltext bearbeitbar; synchronisierte Blöcke anzeigen mit Sprung zum Original;
  5–6 Spalten mit Umbruch. Absätze mit Erwähnung/Inline-Mathe nur im Web bearbeiten; die App meldet `inline2,cols6`.

### Neu – Android: Startseite, Vorlagen für Bearbeitende, leere Einträge verwerfen (Saga-Server 2.5)
- **Eigene Startseite (E2):** Seitenmenü „Als Startseite festlegen“ / „Startseite zurücksetzen“ (Kontoeinstellung
  `start_page`). Beim Kaltstart öffnet die App diese Seite über „Heute“ – „Zurück“ führt zu „Heute“. Nicht nach einer
  Wiederherstellung und nicht, wenn ein Link oder eine Mitteilung schon etwas anderes geöffnet hat.
- **Eintrags-Vorlagen für Bearbeitende (E1):** Wer an einer Datenbank „Bearbeiten“ hat, sieht im „+ Neu“-Menü deren
  Vorlagen (auch die Standardvorlage) und legt daraus an; verwalten bleibt dem Eigentümer vorbehalten.
- **Neue Einträge aus Vorlagen (E4):** Titel bleibt leer, der Vorlagenname steht als Platzhalter („Neues Buch“). Wer
  den Eintrag ohne jede Änderung wieder schließt, verwirft ihn endgültig (der Server prüft selbst; geändert = bleibt).
- Ältere Server: alles wie bisher (kein Menü-Eintrag, kein Verwerfen).

### Behoben – Android: Galerie-Testrunde 27.10.
- **Zahlenformate einheitlich (#10):** Prozent ganzzahlig („41 %“ statt „41,0377 %“, auch berechnete Eigenschaften
  und Eintragsfelder), Euro immer mit 2 Nachkommastellen in der App-Sprache, Fortschritt über 100 % wird echt
  angezeigt („119 %“, Balken voll) statt bei 100 % gedeckelt.
- **Nur lesen / Kommentieren (#11):** Anlege-Schaltflächen („Neuer Eintrag“, „Aufgabe“) bleiben ausgegraut, darunter
  steht jetzt ein Hinweis, warum. „Seite öffnen“ bleibt bedienbar.
- **Spalten (#14):** „Spalten 2 3 4“, „Spalte n“ und „+ Block“ erscheinen nur noch, während man im Spalten-Block
  schreibt (leere Spalte behält „+ Block“) – die Seite liest sich ruhig wie im Web.
- **Relationsfilter:** „enthält“/„enthält nicht“ wertet eine fehlende Verknüpfung (auch Einzelwert) als leere Liste –
  wie Server und Web.

### Neu – Linux: Datenbanken, Diagramme, Zeitleiste, Widgets Etappe 2, Inline-Formen (Saga-Server 2.5, App-Runde Etappe 1)
- **Formeln und Rollups** zeigen ihre Werte (Zahl, Text, Häkchen, Datum, Liste), Fehler als „#Fehler“ mit Erklärung;
  nur lesend („im Web bearbeiten“), berechnete Werte werden nie zurückgeschrieben. Nach dem Speichern erscheinen neue
  Werte sofort. Gruppieren nach Formel/Rollup/Personen (lesend).
- **Personen**: Name und Bild statt Anmeldename, „(ich)“, gelöschte Personen ausgegraut; Auswahl mit Suche (nur Personen
  mit Zugriff), Filter „bin ich“. **Dateien**: anzeigen, speichern/öffnen, hochladen und entfernen.
- **Status mit Gruppen** (○ ◐ ●): Auswahl nach Gruppen, Board nach Gruppen (Ziehen setzt die erste Option der Gruppe),
  Abhaken in der Liste. **Datum mit Uhrzeit und Zeitraum** in der eigenen Zeitzone, Auswahl mit Uhrzeit und Ende;
  Uhrzeit entfernen schickt „Tag/Tag“. **Relative Filter** (gestern, nächste N Tage, überfällig …), genau wie im Web.
- **Unteraufgaben** eingerückt in der Liste, „⛔ blockiert“; Tabellen-Block mit Kopfspalte, Spaltenbreiten und Farben
  (Bearbeiten erhält alle Felder und das Zellen-HTML); Kalender-Woche; Kartenfarben auf Board/Galerie; Zeilenumbruch je Spalte.
- **Diagramm-Ansicht** (Balken, Linie, Fläche, Kreis, Ring, Zahl) mit Cairo gezeichnet, Werte zusätzlich als Tabelle;
  **Zeitleiste** nur lesend (schmal: Liste nach Start). **Widgets**: Wetter (Open-Meteo), Gewohnheiten zum Abhaken,
  Anstehendes, Diagramm.
- **Inline-Formen**: Textfarben, Hintergründe, Erwähnungen (aktueller Name) und Inline-Mathe werden angezeigt und beim
  Bearbeiten erhalten; Absätze mit unbekannten Formen sind nur im Web bearbeitbar. Mathe/Mermaid als Vorschaubild
  (Hinweis bei veraltetem Bild), synchronisierte Blöcke mit Sprung zum Original, 5–6 Spalten mit Umbruch.
- Ältere Server: alles wie bisher (Funktionen nur, wenn der Server sie meldet).

### Neu – Linux: Vorlagen für Bearbeitende, eigene Startseite, leere neue Einträge (Saga-Server 2.5)
- **Eintrags-Vorlagen auch mit „Bearbeiten“:** „Neu“-Menü der Datenbank zeigt ihre Vorlagen, „Neu“ nutzt die
  Standardvorlage; „Vorlagen verwalten“ bleibt beim Eigentümer. Lesen/Kommentieren: keine Vorlagen.
- **Eigene Startseite** als Kontoeinstellung (`start_page`): beim Kaltstart öffnet sich die Startseite des Kontos –
  auch eine geteilte Seite –, solange noch nichts anderes geöffnet wurde; Seitenmenü „Als Startseite festlegen“ /
  „Startseite zurücksetzen“. Ältere Server: wie bisher nur auf diesem Gerät.
- **Neuer Eintrag aus einer Vorlage** hat einen leeren Titel mit dem Vorlagennamen als Platzhalter. Wird er ohne
  jede Änderung wieder geschlossen, wird er endgültig gelöscht (nicht Papierkorb, `POST …/discard`; der Server prüft
  selbst, ob er unverändert ist, sonst bleibt er).
- Mockserver: Vorlagen in `rows`, Anlegen aus Vorlage, `discard`, `start_page`.

### Behoben – Linux: Fix-Runde nach der Galerie-Testrunde
- **Zahlenformate wie im Web:** Prozent ganzzahlig (z. B. „41 %“ statt „41,04 %“), Euro immer mit 2 Nachkommastellen
  in der Schreibweise der App-Sprache (auch in Datenbank-Zellen). Fortschritt über 100 % zeigt den echten Wert
  („119 %“), der Balken bleibt voll.
- **Lesen/Kommentieren:** Schaltflächen „Neuer Eintrag“ und „Neu“ der Datenbank sind ausgegraut mit Hinweis statt
  klickbar mit Fehlermeldung bzw. unsichtbar.
- **Relationsfilter:** Zeilen ohne Verknüpfung gelten bei „enthält“/„enthält nicht“ als leere Liste (wie der Server).
- Tests: `tests/test_fix27.py`.

### Neu – Linux: Vorlagengalerie (Saga-Server 2.5)
- **„Neu“-Knopf mit Menü** → „Aus Vorlage …“, ebenso in der Befehlspalette und im Seitenmenü („Unterseite aus
  Vorlage …“): Liste der Galerie-Vorlagen des Servers (Symbol, Titel, Beschreibung), gruppiert nach Persönlich ·
  Arbeit · Team, in der App-Sprache.
- Bestätigung mit „Enthält: …“, Schalter **„Mit Beispielen“** (Standard an) und – auf einer eigenen Seite –
  „Als Unterseite von …“; danach öffnet sich die angelegte Startseite, der Seitenbaum wird neu geladen.
- Älterer Server oder Galerie abgeschaltet: Einträge ausgeblendet. Fehler (zu viele Anfragen, Server, Rechte) als
  freundlicher Hinweis. Föderierte Seiten und Datenbanken werden nicht als Elternseite angeboten.

### Neu – iOS/Mac, Android, Linux: Favicons für Lesezeichen notfalls direkt vom Gerät (Saga-Server 2.5)
- Liefert der eigene Server das Favicon eines Lesezeichens nicht (z. B. Shops mit Bot-Schutz), lädt die App es der Reihe
  nach aus `icon_direct` direkt von der Seite – wie ein Browser-Tab: höchstens 5 s, höchstens 512 KB, nur Rasterbilder
  (PNG/ICO/JPEG/GIF/WebP, kein SVG) bis 2048 × 2048 Pixel, ohne Cookies und Anmeldedaten, nur Adressen auf dem Host des
  Lesezeichens, keine Weiterleitung von https auf http. Sonst wie bisher der Anfangsbuchstabe.
- Ergebnis lokal zwischengespeichert (7 Tage, Fehlversuch 1 Stunde), beim Abmelden gelöscht; nichts geht zum Server.
- Dienste unverändert; ältere Server (ohne `icon_direct`) wie bisher. iOS/macOS (App Transport Security) und Android
  (Klartext gesperrt) laden nur `https`-Favicons direkt, `http`-Favicons bleiben dort beim Buchstaben.
- Tests: iOS-Logik `Tests/Logic/FaviconTests.swift`, Android `FaviconLogicTest`, Linux `tests/test_favicon.py` (Logik,
  Rückfall in der Dienste-Ansicht, Zwischenspeicher, echter Abruf gegen lokalen Testserver; Mockserver kennt
  `icon_direct`-Seiten).

### Neu – iOS/Mac: Seite gestalten (Saga-Server 2.5)
- **Darstellung** der im Web gestalteten Seiten: Spaltenbreiten (iPad/Mac; iPhone weiter untereinander), Breite und
  Ausrichtung von Bildern und YouTube-Playern (iPhone mindestens 50 %), Text- und Hintergrundfarbe von Blöcken
  (Palette der Auswahl-Farben, hell/dunkel), Toggle-Überschriften (auch im Inhaltsverzeichnis).
- **Seitenmenü:** „Schrift“ (Standard · Serif · Mono) und „Kleiner Text“ neben „Volle Breite“ – nur mit Server 2.5.
- **Block-Menü:** „Farbe“ mit Textfarben und Hintergründen für Text, Überschrift, Liste, Zitat, Toggle und Hinweis.
  Umwandeln behält die Farbe.
- **Unbekannte Blöcke** sind nicht mehr unsichtbar: Hinweis-Karte mit „Im Web öffnen“ (springt zum Block).
- Speichern behält unbekannte Felder in Blöcken und Block-Tunes unverändert (mit Rundreise-Test).

### Neu – iOS/Mac: Widgets in Seiten (Saga-Server 2.5)
- **Anzeige** der im Web eingerichteten Widget-Blöcke als Karte (Titel, Größe S/M/L, Karte oder schlicht, Akzentfarbe
  aus der Palette), auch in Spalten und Toggles: **Uhr** (lokal tickend, Zeitzone, 12/24 h, Sekunden, Zeigeruhr),
  **Countdown** (bis/seit, Tage oder unter einem Tag Std./Min.), **Fortschritt** (fest oder aus einer Datenbank),
  **Kennzahl** (Zahl/Prozent/Euro in der App-Sprache, Ziel), **Zitat** (vom Server; feste Zitate notfalls lokal nach
  „täglich“/„je Öffnen“).
- Werte vom Server beim Öffnen der Seite und beim Zurückkehren in die App; freundliche Hinweise bei fehlendem Zugriff,
  gelöschter Quelle, unvollständiger Einrichtung, zu vielen Einträgen, älterem Server und fremden Servern ohne Widgets.
  Unbekannte Widget-Arten: „Widget – neuere Version nötig“.
- **Block-Menü:** „Im Web bearbeiten“ (springt zum Block). Die App speichert Widget-Blöcke unverändert (mit Rundreise-Test).

### Neu – iOS/Mac: Vorlagengalerie, einfache Auswahl (Saga-Server 2.5)
- **„Neue Seite“ → „Aus Vorlage …“** (iPhone/iPad: langes Drücken auf den Knopf; Mac: Pfeil am Knopf, Menü „Ablage“
  und Befehlspalette) sowie **„Unterseite aus Vorlage …“** im Seitenmenü eigener Seiten: Liste der Galerie-Vorlagen des
  Servers in der App-Sprache (Icon, Titel, Beschreibung), gruppiert nach Persönlich · Arbeit · Team.
- Antippen → kurze Bestätigung mit „Enthält …“ und Schalter **„Mit Beispielen“** (Standard an) → „Verwenden“ legt die
  Vorlage an, lädt die Seitenliste neu und öffnet die Startseite der Vorlage.
- Server ohne Galerie (älter, 404) oder abgeschaltet: Einträge bleiben ausgeblendet. Fehler (keine Rechte, zu viele
  Versuche, Meldung des Servers) als freundlicher Hinweis; Logik mit Logic-Tests.

### Neu – Linux: Seite gestalten (Darstellung, Farbe, Schrift) und Rückfall-Karte
- **Darstellung:** Spaltenbreiten ab 700 px Seitenbreite (schmaler untereinander), Breite und Ausrichtung von Bildern und
  YouTube-Playern, Text- und Hintergrundfarbe von Blöcken (hell/dunkel), Toggle-Überschriften, Schrift Serif/Mono und
  kleiner Text.
- **Block-Menü:** „Farbe“ (Standard, 9 Textfarben, 9 Hintergründe). **Seitenmenü:** „Schrift“ und „Kleiner Text“ – nur mit Server 2.5.
- **Unbekannte Blöcke:** Hinweis-Karte mit „Im Web öffnen“ statt `[typ]`.
- Umwandeln und Kopieren/Einfügen behalten Block-Tunes (Farbe); Speichern behält unbekannte Felder (mit Rundreise-Test).

### Neu – Android: Vorlagengalerie „Aus Vorlage …“ (Saga-Server 2.5)
- Das „+“ der Seitenleiste wird zum Menü **Neue Seite · Aus Vorlage …**, sobald der Server die Vorlagengalerie
  anbietet (sonst legt „+“ wie bisher direkt eine Seite an). Langdruck an einer eigenen oder mit „Bearbeiten“ geteilten
  Seite: „Aus Vorlage …“ als Unterseite (nicht bei Datenbanken und Seiten anderer Saga-Instanzen).
- Liste in der App-Sprache mit Icon, Titel und Beschreibung, gruppiert nach Persönlich · Arbeit · Team. Antippen →
  Bestätigung mit „Enthält: …“, Schalter **Mit Beispielen** (Standard an) und – wenn eine Seite offen ist –
  „Unter „…““. Danach öffnet die angelegte Startseite, die Seitenliste wird neu geladen.
- Älterer Server (404): Eintrag ausgeblendet. Freundliche Meldungen bei zu vielen Vorlagen in kurzer Zeit (429),
  fehlender Berechtigung (403), nicht möglicher Elternseite (400, Meldung des Servers) und verschwundener Vorlage.
- Unit-Tests für tolerantes Parsing, Gruppen, Anfrage und Fehlerfälle; Texte in de/en/es/ru/th.

### Neu – Android: Widgets in Seiten anzeigen (Saga-Server 2.5)
- Block **Widget** als Karte mit Titel, Größe (S/M/L), Stil (Karte/schlicht) und Akzentfarbe aus der Palette: **Uhr**
  (tickt lokal, Zeitzone, 12/24 h, Sekunden, analoge Zeigeruhr), **Countdown** (bis/seit, Tage oder Std./Min.),
  **Fortschritt** (fester Wert oder aus einer Datenbank), **Kennzahl** (Zahl/Prozent/Euro in App-Sprache, optional mit Ziel),
  **Zitat** (feste Liste täglich/zufällig oder aus einer Datenbank). Auch in Spalten und Toggles.
- Werte über `GET /api/notes/{id}/widgets` beim Öffnen und beim Zurückkehren in die App; freundliche Hinweise bei fehlendem
  Zugriff, gelöschter Quelle, falscher Einrichtung, zu großer Datenbank, älterem Server und Seiten anderer Server.
- Unbekannte Widget-Arten: „Widget – neuere Version nötig“. Einstellungen nur im Web („Im Web bearbeiten“ im Block-Menü);
  Widget-Blöcke werden unverändert gespeichert (mit Rundreise-Test).

### Neu – Linux: Widgets in Seiten (Anzeige, Saga-Server 2.5)
- Block `widget` als native Karte (Titel, Größe S/M/L, Karte/schlicht, Akzentfarbe): **Uhr** (Zeitzone, 12/24 h,
  Sekunden, Zeigeruhr; tickt nur, solange sichtbar), **Countdown** (bis/seit, Tage oder Std./Min.), **Fortschritt**,
  **Kennzahl** (Zahl, Prozent, Euro in der Schreibweise der Sprache), **Zitat** – auch in Spalten und Toggles.
- Werte aus der Datenbank kommen vom Server (beim Öffnen und wenn das Fenster wieder aktiv wird); freundliche Hinweise
  bei fehlendem Zugriff, gelöschter Quelle, älterem Server, Föderation ohne Widgets und offline – ein Fehler beim
  Neuladen lässt die zuletzt geladenen Werte stehen.
- Einstellungen nur im Web: Block-Menü „Im Web bearbeiten“. Unbekannte Widget-Arten: „Widget – neuere Version nötig“.
  Widget-Blöcke bleiben beim Speichern unverändert (mit Rundreise-Test).

### Neu – Android: Seite gestalten (Darstellung, Farbe, Schrift) und Rückfall-Karte
- **Spaltenbreite:** Gewichte der Spalten (`cols[].w`) gelten ab 600 dp Breite; auf Telefonen weiter untereinander.
- **Bilder und Videos:** Breite (`width`, auf Telefonen mindestens 50 %) und Ausrichtung links/Mitte/rechts wie im Web;
  „Volle Breite“ gewinnt. Link-Karten bleiben unverändert.
- **Block-Farbe:** Text- oder Hintergrundfarbe aus der Saga-Palette (hell/dunkel lesbar) wird angezeigt und lässt sich
  über „Farbe“ in der Werkzeugleiste setzen (Absatz, Überschrift, Liste, Zitat, Toggle, Hinweis).
- **Schrift und kleiner Text je Seite:** Seitenmenü „Schrift und Textgröße“ (Standard · Serif · Mono, kleiner Text);
  erscheint nur mit Servern, die die Felder liefern.
- **Toggle-Überschriften:** Titel in Überschriftengröße (H1–H3).
- **Unbekannte Blöcke:** einheitliche Karte „Dieser Block lässt sich in der App noch nicht anzeigen.“ mit „Im Web
  öffnen“ (springt zum Block). Unbekannte Felder und Block-Einstellungen bleiben beim Speichern erhalten.

### Behoben – Android: Anrufe über den Knoten (Kamera, Bildschirm, neue Teilnehmende)
- **Kamera:** Die Simulcast-Schichten hatten je Schicht eigene Bildrate und zeitliche Schichten – wie auf iOS kann
  WebRTC damit das 720p-Bild nicht kodieren. Jetzt alle Schichten mit denselben Werten, die Bildrate wird nur
  gemeinsam begrenzt (Energiesparen).
- **Bildschirm teilen:** Bei stehendem Bildschirm liefert Android keine neuen Bilder; ein vom Knoten angefordertes
  Schlüsselbild kam erst mit der nächsten Änderung. Die App wiederholt jetzt das letzte Bild alle 500 ms.
- **Knotenwechsel:** Kamera ein- oder Teilen gestartet, während die App gerade zu einem anderen Knoten wechselte – auf
  der neuen Verbindung ging dann kein Bild. Die Spuren werden beim Übernehmen abgeglichen.
- **Neue Teilnehmende:** Belegte der Knoten den Platz eines neuen Geräts, bevor dessen Schlüssel ankam, räumte die
  App die Schlüssel zwei Sekunden später wieder weg – Ton und Bild des Neuen blieben auf diesem Platz aus.
- Nach dem Auflegen entsteht keine Verbindung zum Knoten mehr (blieb sonst bis zum App-Ende liegen).

### Behoben – iOS/Mac: Bildschirm teilen über den Knoten blieb beim Gegenüber schwarz
- Ursache: Die verwendete WebRTC-Bibliothek legt für einen Sender **ohne Spur** keine Ende-zu-Ende-Verschlüsselung
  (FrameCryptor) an. Der Bildschirm-Sender ist beim Verbindungsaufbau leer, die Spur kommt erst mit dem Teilen – die
  Bilder gingen dann unverschlüsselt zum Knoten, das Gegenüber verwarf sie und sah nur eine schwarze Fläche. Gleiches
  galt für die Kamera, wenn sie erst im laufenden Anruf eingeschaltet wurde.
- Jetzt wie in der Android-App: Für das Anlegen der Verschlüsselung hängt kurz eine Platzhalter-Spur am Sender. Lässt
  sich an einem Sender trotzdem keine Verschlüsselung anlegen, wird die Verbindung zum Knoten gar nicht erst aufgebaut –
  kein Bild und kein Ton geht unverschlüsselt hinaus.
- Tests: `HornE2EVectorsTests.testLoopbackTrackSetLater` (Spur nach der Aushandlung, mit und ohne Schlüssel beim
  Empfänger), `HornNodeTests.testScreenShareStartedLater` (Teilen beginnt im laufenden Anruf über einen lokalen Knoten).

### Behoben – iOS: Bildschirm teilen über den Knoten kam stark verzögert an und blieb stehen
- Bei stehendem Bildschirm liefert iOS (ReplayKit) keine neuen Bilder. Der Knoten fordert beim Belegen des
  Bildschirm-Platzes und nach Verlusten ein Schlüsselbild an, das WebRTC aber erst mit dem nächsten Bild kodiert –
  bis zur nächsten Änderung am Bildschirm sah das Gegenüber nichts oder ein stehendes Bild.
- Die App wiederholt jetzt das letzte Bild alle 500 ms, solange keine neuen kommen (auch am Mac, ScreenCaptureKit
  verhält sich gleich). Gleiche Bilder kosten als Delta kaum Bitrate.
- Nachweis gegen einen lokalen Knoten (`HornNodeTests.testScreenShareSparseFrames*`, Bilder wie aus der Erweiterung
  884×1920): ohne Wiederholung 0 Bilder nach 5 s, mit Wiederholung sofort und bei jeder Änderung.

### Behoben – iOS/Mac: Profilbilder verschwanden weiterhin während die App lief
- Zweite Ursache neben dem leeren `304`: iOS leert den Bild-Speicher der App von selbst (Hintergrund, Speicherdruck).
  War das Bild weg, die letzte Prüfung aber jünger als 10 Minuten, zeigte die App Initialen statt es neu zu lesen – bis
  zum Neustart. Jetzt liest sie es neu (meist ohne Netz aus dem Zwischenspeicher von iOS).
- „1 people“/„1 Personen“ in der Chatliste: Personenzahl jetzt mit Einzahl (de/en/es; ru hatte schon Pluralformen).

### Neu – alle Apps: aufgeräumte Einstellungen und Update-Hinweis
- Die Einstellungen sind wie in anderen Apps geteilt in **Konto**, **Einstellungen** und **Info** (iOS/Android:
  Unterseiten, Mac: Tabs im Einstellungsfenster, Linux: drei Seiten im Einstellungsdialog, Mein Backup, Mitteilungen
  und Chats & Geräte als Unterseiten).
- Unter **Info** stehen die Versionen von App und Server. Gibt es im eigenen Kanal (Testversion bzw. stabil) eine neuere
  Version, zeigt die App das an. Eine einzige Schaltfläche: **Nach Updates suchen**, solange nichts Neues bekannt ist,
  sonst **Update** (Android: APK, Mac: Selbst-Update bzw. DMG, Linux: Release-Seite; iOS nur als Hinweis, das Update
  kommt über die Geräteverwaltung). Geprüft wird höchstens alle 12 Stunden; der Hinweis lässt sich abschalten.
- Die CI legt dafür `stable.json`/`testing.json` in den Zweig `appcast` (`tools/update-info.py`).
- Android: Startseite mit Profilbild und Name (→ Konto), „Einstellungen“ (Allgemein · Benachrichtigungen · Chat ·
  Dienste) und „Info“ mit Punkt bei bekanntem Update; „Update“ öffnet die APK von GitHub. Test `UpdateHintTest`.

### Behoben – iOS: Anrufe über den Knoten klingeln bei geschlossener App
- Seit Anrufe über Gjallarhorn-Knoten laufen, kommen auch 1:1-Anrufe als Art `call.group` (mit `dm`). Der Server
  schickt sie jetzt (wie Gruppenanrufe) als VoIP-Mitteilung; die App zeigt sie in CallKit richtig an: bei 1:1 den Namen
  der Person, bei Gruppen den Chatnamen (ohne bekannten Namen den Text „Gruppenanruf von …“), Video aus `media`.
- Annehmen auf dem Sperrbildschirm tritt dem Raum über den Knoten bei (wie in der App), auch wenn CallKit schneller
  angenommen hat, als die App den Anruf abfragen konnte; die Audio-Session aktiviert CallKit.
- Legt die anrufende Person auf, nimmt ein anderes eigenes Gerät an, wird die Einladung anderswo abgelehnt oder läuft
  das Klingeln ab (auch wenn der Gruppenanruf ohne mich weiterläuft), endet der CallKit-Anruf sofort. Ein schon
  beendeter Anruf wird gemeldet und gleich beendet; klingelt ein gemeldeter Anruf nach 20 s in der App nicht, endet er.
- Ist die App offen, zeigt sie Anruf-Mitteilungen des Servers nicht zusätzlich als Banner mit Ton (kein doppeltes
  Klingeln). Logiktests `VoipGroupTests`.

### Behoben – iOS/Mac: 1:1-Videoanruf über den Knoten zeigte kein Bild des Gegenübers
- Lief ein Videoanruf über einen Gjallarhorn-Knoten (z. B. mit „Alle Anrufe über Knoten“), war der Ton da, aber beide
  sahen vom Gegenüber nur die Initialen. Ursache: Die Kamera-Schichten (Simulcast) hatten je Schicht eine andere
  Bildrate und andere zeitliche Schichten; damit kodierte WebRTC ein Kamerabild in voller Größe gar nicht. Alle
  Schichten haben jetzt dieselben Werte, Energiesparen begrenzt die Bildrate gemeinsam. Betraf auch Gruppenanrufe
  über den Knoten von iPhone, iPad und Mac aus.
- Integrationstest gegen einen lokalen Knoten mit zwei Seiten und Testbild 1280×720 (`HornNodeTests.testOneToOneVideo*`),
  Logiktest `HornCamTests`.

### Behoben – Android: eingehende Anrufe klingeln bei geschlossener App durchgehend
- Bei geschlossener App klingelte bzw. vibrierte ein Anruf nur einmal (Pixel, gesperrt wie entsperrt). Die App
  klingelt jetzt selbst: Klingelton in Schleife und wiederholte Vibration, bis angenommen, abgelehnt, auf einem
  anderen Gerät angenommen oder aufgelegt wird; Stumm, Vibration, Ruftonlautstärke und „Bitte nicht stören“ gelten.
- Neuer Mitteilungskanal ohne eigenen Ton (der alte wird entfernt); ein kurzer Vordergrund-Dienst hält die App
  während des Klingelns wach. Test `RingLogicTest`.

### Behoben – iOS/Mac: Profilbilder verschwanden nach einigen Minuten
- Nach etwa 10 Minuten zeigten Chatliste, Konto und Mitglieder nur noch Initialen, bis die App neu startete. Ursache:
  Bei der Nachfrage „Bild unverändert?“ (ETag) reichte iOS die Antwort `304` manchmal leer durch, und die App wertete
  das als „kein Bild“. Ein leeres `304` gilt jetzt als „unverändert“ (das Bild bleibt); fehlt es im Speicher, lädt die
  App es einmal ohne Zwischenspeicher neu.

### Behoben – alle Apps: Schaltflächen mit Vorlage auf Seiten eines anderen Servers
- Auf einer über Servergrenzen geteilten Seite meldete „Neuer Eintrag“ mit Vorlage „Eintrag nicht angelegt: Nicht
  gefunden“. Android, iOS/Mac und Linux schicken die Seite mit der Schaltfläche (`via`) jetzt auch bei negativer
  Seiten-ID; der Server reicht den Eintrag an den Server des Eigentümers weiter (Server mit Fähigkeit `tplbtn`).
  Android-Test `ButtonEntryFedTest`.

### Neu – macOS: Die App aktualisiert sich selbst (DMG von GitHub)
- Die Mac-App aus der DMG erkennt neue Versionen, bietet sie an („Installieren“, „Später“, „Überspringen“), installiert
  auf Wunsch und startet neu. Menü „Saga → Nach Updates suchen …“; automatische Prüfung alle 4 Stunden, abschaltbar
  in den Einstellungen unter „Updates“. Testversionen erhalten neue Testversionen, Releases nur Releases.
- Updates und Update-Liste sind mit EdDSA signiert (Sparkle 2); Apps aus eigenen Builds oder MDM und iOS sind nicht
  betroffen. Die erste DMG mit Selbst-Update einmal von Hand installieren.

### Neu – alle Apps: Graph der Seiten wie in Obsidian (Server 2.5)
- „Graph“ in der Seitenleiste zeigt alle Seiten und ihre Verbindungen (Verweise im Text, Unterseiten,
  Datenbank-Relationen, auf Wunsch Tags als Knoten); „Lokaler Graph“ im Seitenmenü zeigt die Nachbarn einer Seite in
  Tiefe 1 oder 2. Zoomen, verschieben, Knoten ziehen, Suche und Filter; Antippen zeigt eine Karte mit „Öffnen“.
- iOS/iPadOS/macOS, Android und Linux; am Mac auch über „Gehe zu“ (⇧⌘G) und ⌘+/⌘−/⌘0. Für VoiceOver, TalkBack und
  Orca gibt es eine Listenansicht. Mit älteren Servern erscheint „Braucht Server 2.5“.

### Neu – Android: Widgets „Heute“ und „Seite“
- „Heute“ zeigt die Termine des Tages und offene Aufgaben (heute fällig, überfällig oder ohne Datum); der Kreis hakt
  eine Aufgabe direkt im Widget ab, „+“ öffnet „Heute“ mit dem Eingabefeld für eine neue Aufgabe. Offline bleibt der letzte Stand mit Uhrzeit stehen.
- „Seite“ zeigt eine frei gewählte Seite mit Symbol, Titel und Textanfang; antippen öffnet sie in der App.
- Die Widgets nutzen die Anmeldung der App und werden beim Abmelden geleert.

### Neu – iOS/macOS: Lesezeichen aus dem Teilen-Blatt (Server 2.5)
- Wer einen Link teilt (z. B. aus Safari), kann ihn jetzt als „Lesezeichen“ unter „Dienste“ ablegen: Name aus dem
  Seitentitel, Kategorie aus den vorhandenen wählbar. Die zuletzt benutzte Art und Kategorie sind vorausgewählt.
  Ältere Server melden, dass sie das noch nicht können.

### Geändert – Android: Links öffnen im Standard-Browser
- Links aus Seiten, Diensten, Lesezeichen, Datenbanken und dem Chat öffnen im Standard-Browser des Geräts statt in
  einem eingebetteten Tab. Anmeldungen (Saga, Nextcloud, Sicherheit) laufen weiter im eingebetteten Tab, damit die
  Rückkehr in die App klappt.

### Neu – Android und Linux: Datenbank-Kopf, Vorlagen verwalten, KI ordnet zu (Server 2.5)
- Wie auf iOS/macOS: eingebetteter Datenbank-Block mit ausblendbarem Titel (Android: Block antippen → „Titel
  ausblenden“; Linux: ⚙ → „Dieser Block“, dort auch die Ansichts-Reiter).
- Vorlagen einer Datenbank: Android bietet sie jetzt unter „Neuer Eintrag ▾“ an (vorher gar nicht), dazu
  „Vorlagen verwalten …“ auf Android und Linux (umbenennen, bearbeiten, duplizieren, Standard für „Neu“, „Keine
  Vorlage mehr“, Papierkorb, neue Vorlage). Linux: „Neu“ nimmt die Standardvorlage, „Leerer Eintrag“ bleibt leer.
- KI-Assistent → „Diese Seite“ → „Datenbank zuordnen“: Vorschläge je Eintrag, abhaken und übernehmen.

### Verbessert – Android und iOS/macOS: weniger Akku in Anrufen über einen Knoten
- Bisher kodierte die App das eigene Kamerabild immer in allen Schichten (UDP: 1/4, 1/2 und volle Größe), auch wenn
  niemand sie braucht. Jetzt: allein im Raum (z. B. beim Klingeln) keine; zu zweit ohne die kleine Kachel-Schicht;
  im Energiesparmodus oder wenn das Gerät heiß wird ohne die volle Größe und höchstens 15 fps. Wer beitritt, bekommt
  das Bild binnen Sekunden. Gilt für 1:1 über einen Knoten und Gruppenanrufe (iOS: Stromsparmodus bzw. Gerät
  „ernsthaft“ heiß).

### Neu/Behoben – Anrufe: eigenes Bild verschiebbar und ausblendbar, Knöpfe nach dem Drehen
- Eigenes Kamerabild (1:1 und zu zweit über einen Knoten) in jede Ecke ziehen – rastet ein – oder mit dem kleinen
  Knopf am Bild ausblenden (bleibt als Knopf in der Ecke, Tippen zeigt es wieder). Das Gerät merkt sich beides.
  VoiceOver/TalkBack: Aktion „Eigenes Bild verschieben“. iOS/iPadOS/macOS und Android.
- iOS: Nach dem Drehen (quer → hoch) blieb die Knopfreihe auf der Querformat-Breite – der Anrufbildschirm war breiter
  als das Gerät, Knöpfe und eigenes Bild links/rechts abgeschnitten. Die Breite kommt jetzt vom Fenster.
- Android: Bis zu sechs Knöpfe mit festen 64 dp passten auf schmalen Geräten bzw. mit großer Anzeigegröße nicht in
  die Reihe (z. B. OnePlus). Die Knöpfe richten sich jetzt nach der verfügbaren Breite (Kreis mindestens 44 dp).

### Behoben – alle Apps: Schaltfläche mit Vorlage auf geteilten Seiten
- „Neuer Eintrag“ mit Vorlage aus einer nicht geteilten Datenbank des Eigentümers legte für andere Personen nichts an.
  Die Apps (iOS/macOS, Android, Linux) schicken jetzt die Seite mit der Schaltfläche mit (`via`, braucht Server 2.5).

### Neu – iOS/iPadOS/macOS: Datenbank-Kopf, Vorlagen verwalten, KI ordnet zu (Server 2.5)
- Eingebettete Datenbank: unter „Ansicht“ → „Dieser Block“ lassen sich Datenbanktitel und Ansichts-Reiter je Block
  ausblenden (wie im Web, im Block gespeichert).
- „Neu ▾“ → „Vorlagen verwalten …“ (auch unter „Ansicht“): umbenennen, bearbeiten, duplizieren, Standard für „Neu“,
  „Keine Vorlage mehr“, Papierkorb, neue Vorlage. „Neu“ nimmt die Standardvorlage, „Leerer Eintrag“ bleibt leer.
- KI-Assistent → „Diese Seite“ → „Datenbank zuordnen“: Vorschläge je Eintrag für eine Eigenschaft, abhaken und
  übernehmen. Android und Linux folgen.

### Behoben – Android: Mitteilungen bei geschlossener App
- Die Abfrage „Mitteilungen erlauben?“ erteilte nur die Android-Berechtigung; Mitteilungen auf dem Gerät musste man
  zusätzlich unter Einstellungen → Mitteilungen einschalten – sonst kam bei geschlossener App nichts an (geöffnet
  zeigte die App Neues über die Live-Verbindung, deshalb fiel es kaum auf). Jetzt schaltet „Erlauben“ sie gleich ein
  (eigene Verbindung bzw. der installierte UnifiedPush-Verteiler), und beim App-Start werden sie für alle
  eingeschaltet, die die Berechtigung schon erteilt, Mitteilungen aber nie bewusst ausgeschaltet haben.
- Geprüft im Emulator: App im Hintergrund, aus den Letzten gewischt, Prozess beendet, Doze, nach Neustart und nach
  App-Update – die Mitteilung kommt jeweils, Antippen öffnet den Chat. (Nach „Stoppen erzwingen“ in den
  System-Einstellungen bleibt Android-bedingt alles aus, bis die App wieder geöffnet wird.)

### Behoben – Android: Funde aus dem 2.5-Test
- Seiten-Editor: Einfügen/Formatieren scrollt, Hoch/Runter/Löschen/Fertig bleiben rechts fest sichtbar.
- Datenbank-Tabelle: Pfeil am rechten Rand, wenn weitere Spalten folgen (antippen scrollt weiter); Filter-Wert mit
  Beschriftung; Auswahl-Chips im Dunkelmodus gut lesbar.
- Papierkorb: „noch x Tage“ rundet nicht mehr auf (29,5 Tage = „29“, unter einem Tag „1“).
- Seitenleiste: Einträge mit Freigabe-/Ungelesen-Hinweis, aber ohne Unterseiten, stehen bündig mit den anderen.
- Einstellungen: das eigene Gerät ist als „dieses Gerät“ markiert (ohne eigenes Abmelden – dafür gibt es „Abmelden“);
  nach der Rückkehr aus einer Unterseite steht die Liste wieder an derselben Stelle.
- Neuer Chat: ausgewählte Personen als Chips mit ×; Kopfzeile eines Föderations-Chats mit Anwesenheit kürzer
  (Schloss-Symbol statt E2E-Text).
- Anruf: Hinweis, wenn die Kamera nicht startet; das eigene Bild ist in der Kachelansicht immer dabei.
- Mitteilungen werden nach einer neuen Anmeldung automatisch eingeschaltet (wie nach dem Erlauben).
- **Schaltflächen** „Neuer Eintrag“ legen jetzt wirklich einen Eintrag in der Datenbank an (leer oder aus der
  gewählten Vorlage, Titel mit `{datum}`) und öffnen ihn – bisher öffneten sie nur die Datenbank. „Aufgabe“-Knöpfe
  legen die Aufgabe an; doppeltes Tippen legt nichts doppelt an.
- **GIFs** laufen animiert (Seiten, Chat, Immich) statt nur das erste Bild zu zeigen.

### Neu – iOS/iPadOS/macOS: eigene Lesezeichen
- In „Dienste“ lassen sich eigene Lesezeichen jetzt anlegen (+), bearbeiten und löschen (lange drücken bzw.
  Rechtsklick) – wie im Web und auf Android. Felder: Adresse, Name, Kategorie, Symbol (selfh.st). Standard-Kategorien
  („Lesezeichen“, „Dienste“) erscheinen in der App-Sprache statt in der Sprache des Kontos.

### Behoben – Editor und Anrufe (alle Apps)
- „/“ im letzten Listenpunkt öffnet das Block-Menü wie im Absatz (Android, iOS/iPadOS/macOS): Die Wahl beendet die
  Liste und setzt den neuen Block dahinter. Mitten in einer Liste bleibt „/“ normaler Text.
- Gruppenanrufe in freien Gruppen zeigen den Gruppennamen statt „Gruppenanruf“ – der Name ist Ende-zu-Ende-
  verschlüsselt, die Apps nehmen ihn jetzt aus der eigenen Chatliste (beim Starten, Beitreten und Klingeln).

### Behoben – „Hierher übernehmen“ bei Anrufen über einen Knoten
- Mit „Alle Anrufe über Knoten (auch 1:1)“ wurde ein Anruf nicht übernommen (z. B. iPhone → Mac): Das neue Gerät hat
  keine Direktverbindung zum alten und meldete es nur beim Server ab – das alte telefonierte weiter. Jetzt bekommt
  das alte Gerät „übernommen“ über den Signalweg des Knotens und beendet den Anruf; verschwindet es aus der
  Teilnehmerliste, während ein anderes eigenes Gerät dabei ist, beendet es ihn ebenfalls. Android kann jetzt auch
  über einen Knoten übernehmen (bisher trat es dort nur als Begleitgerät bei).

### Behoben – Mac: Cursor im Editor versetzt
- Beim Bearbeiten stand der Cursor ~5 pt rechts neben Platzhalter und Text, und in Listen/Checklisten saß die Zeile
  tiefer als Kästchen bzw. Aufzählungszeichen. Innenrand des Mac-Textfelds ausgeglichen, Grundlinie angegeben.

### Geändert – Android wie iOS: Seitenkopf, Tags, Datenbanken
- **Titelbilder auf Seiten** (fehlten bisher ganz): über die volle Breite mit gespeicherter Position; antippen =
  Ändern/Entfernen. Das Symbol (Emoji oder Bild) sitzt halb darüber; antippen öffnet die Auswahl (Emoji, eigenes
  Bild, Zufällig, Entfernen). Fehlt eins davon: „Symbol hinzufügen“ / „Titelbild hinzufügen“.
- **Tags** unter dem Titel („+ Tag“ mit Vorschlägen, × zum Entfernen) und **„Verlinkt von“** am Seitenende.
- **Datenbanken:** eine kompakte Zeile wie auf iOS – Ansicht als Auswahl-Menü (inkl. „Ansicht bearbeiten“/„Neue
  Ansicht“), Suche als Symbol, Filter und Sortieren als Symbole mit Zähler, „Neuer Eintrag“; „x von y“ nur beim
  Filtern. Galerie-Karten ohne Bild ohne leere Fläche, Symbol vor dem Namen.
- Eigenes Profilbild oben in der Seitenleiste (tippen = Einstellungen); Favoriten-Stern als Umriss, solange die Seite
  kein Favorit ist.
- Titelbild **neu positionieren** (senkrecht ziehen, Speichern/Abbrechen) und **Chats durchsuchen** (Name) wie auf iOS.

### Geändert – Anruf-Oberfläche vereinheitlicht (iOS/iPadOS/macOS, Android, Web)
Gemeinsame Regeln in `docs/ANRUF-UI.md`:
- Kopf: Titel (Gegenüber bzw. Gruppe), Dauer direkt darunter, eine Sicherheitszeile; Teilnehmenden-Chip mit Zahl nur
  in Gruppen (`11/12` erst nahe der Grenze), im 1:1 keiner.
- Ab drei Geräten ist das eigene Bild eine normale Kachel „Du“; drei Kacheln: zwei oben, die dritte über die volle
  Breite. Zu zweit: eigenes Bild klein, abgerundet, auf iOS ziehbar.
- Bildschirm geteilt: ein neutraler Hinweis „… teilt den Bildschirm“ am geteilten Bild statt eines Banners; rot nur
  für die eigene Freigabe. Der Hinweis vor dem Teilen sagt in Gruppen „sehen alle im Anruf“.
- Namensleiste: Name vor Gerät, Pseudonym-Handles in der Mitte gekürzt, eigene Kachel nur „Du“, 70 % deckend.
- „<Gastgeber> hat dich stummgeschaltet“ bleibt über der Bedienleiste stehen, bis man das Mikrofon selbst einschaltet.
- Android: Knöpfe beschriftet, Chips mit 48-dp-Trefferfläche; iOS: Klingeln als „Eingehender (Video-)Anruf“,
  Ende-Bildschirm ohne Sicherheitszeile, Gruppen mit Gruppen-Symbol.

### Behoben – Anrufe über Knoten (Test mit echten Servern, 24.10.)
**iOS/iPadOS/macOS, Android:**
- **1:1 über Knoten** („Alle Anrufe über Knoten“ am Server) klingelt und läuft jetzt wie ein 1:1-Anruf – vorher
  „Gruppen-Videoanruf“ beim Klingeln und „Gruppenanruf“ als Titel. Das Anruf-Objekt meldet `dm: true`.
- **Zu zweit über Knoten** (1:1 bzw. Gruppenanruf mit nur noch einer weiteren Person): Gegenüber groß, eigenes Bild
  klein in der Ecke wie beim direkten 1:1 – vorher zwei schmale Hochkant-Kacheln, das Bild des Gegenübers stark
  beschnitten. Android: das große Bild ist dann kein Medien-Overlay mehr, sonst verschwand das eigene Bild dahinter.
- **iOS: „Verschlüsselung wird geprüft …“** blieb in jedem Anruf über Knoten stehen, obwohl Frame-E2E aktiv war
  (die Anzeige wurde aus den – im Knoten-Anruf leeren – Mesh-Verbindungen neu berechnet).
- iOS (nur Debug): Startparameter `-hkCallAutoAnswer` gilt auch für Raum-Anrufe (Tests im Simulator).

### Neu – Saga 2.5: Chat-Stufe 3 und Chat-Grundlagen
**iOS/iPadOS/macOS, Android, Linux:**
- **Chat-Stufe 3:** Die Apps melden `X-Saga-Chat: 3`; Chats `v: 3` laufen über den Weg der Chats über Servergrenzen
  (Handles statt Anmeldenamen), lokal ohne Hinweise auf andere Server. Die Vertrauensstufe „Überprüft“ wird von
  Anmeldenamen auf Handles übernommen, wenn der Identitätsschlüssel gleich ist („Neue Darstellung, gleicher Schlüssel“).
  Altbestand bis zum Umstellpunkt bleibt im Format v1 lesbar; wird ein Chat beim Senden umgestellt, sendet die App neu
  im Format v2.
- **Reaktionen:** Schnellleiste mit 6 Emojis und Emoji-Auswahl, Chips unter der Nachricht, „Reaktionen von …“ –
  Ende-zu-Ende verschlüsselt, live.
- **Nachricht bearbeiten:** eigene Nachrichten bis 24 Stunden, höchstens 20-mal, Hinweis „bearbeitet“, live.
- **Sprachnachrichten:** Aufnahme als Opus (24 kbit/s) in Ogg, Vorschau, Hinweis nach 14 und Stopp nach 15 Minuten,
  unter 1 s verworfen (Ogg-Granule nach RFC 7845); Wiedergabe mit Wellenform und Tempo 1×/1,5×/2×.
- Tests: Vektoren `chat_v3.json` (Reaktionen, Ablehnungen, Bearbeiten, Vertrauens-Übernahme), Ogg/Opus, Wellenform –
  nie mit dem Mikrofon.

### Neu – Saga 2.5: Gruppenanrufe über Gjallarhorn-Knoten
**iOS/iPadOS/macOS, Android:**
- **Große Gruppenanrufe:** Meldet der Server `topo: horn`, messen die Apps die Knoten, verbinden sich mit dem besten
  (Ton und Bild auf TCP/TLS getrennt, auf UDP gebündelt, sonst TURN-TLS über den Knoten) und wechseln bei Abbruch,
  Wartung oder deutlich besserem Weg ohne Unterbrechung. Kleine Anrufe bleiben im Mesh.
- **Ende-zu-Ende verschlüsselt (saga-horn/v1):** Jeder Rahmen wird vor dem Knoten mit FrameCryptor verschlüsselt; die
  Schlüssel gehen über den versiegelten Signalweg, Runensiegel zum Vergleichen.
- **Oberfläche:** Kacheln (Handy 4, Tablet/Mac 9 bewegte Bilder), Sprecheransicht, Bildschirm teilen, Weg mit
  Qualitätspunkt, Teilnehmerliste mit Stummschalten/Entfernen für den Gastgeber, Bild im Bild.
- **Über Servergrenzen und Kaskade:** Die Apps melden ihre Kennungen an den Knoten im versiegelten Zustand (`state.hp`)
  und ordnen damit auch Teilnehmende an Knoten anderer Server zu. Bleibt ein Gruppenanruf über Servergrenzen ohne Knoten
  (`horn_mesh`), zeigen die Apps den Hinweis des Servers einmal an.
- **Bild über TCP/TLS:** Der Knoten setzt dort `playout-delay`; die Apps handeln die Erweiterung unverändert aus.
- **WebRTC:** iOS/macOS und Android auf webrtc-sdk 150.7871.01 (FrameCryptor mit HKDF).

### Neu – Android: Push ohne Verteiler
- Ist kein UnifiedPush-Verteiler installiert, hält die App selbst eine sparsame Verbindung zum eigenen Server
  (Vordergrund-Dienst, abschaltbar, Lebenszeichen im gelernten Abstand). Wird ein Verteiler installiert, schaltet sie um.
  Push-Einstellungen zeigen Stand und Erklärung; die Akku-Ausnahme wird nur erklärt, nie erzwungen.

## [2.4.0] – 2026-10-20

Passt zu Saga-Server 2.4. **Die neuen Funktionen brauchen Saga-Server 2.4; ältere Server funktionieren weiter**
(dort und bei Gegenstellen mit Saga 2.3 blenden die Apps die neuen Funktionen aus und arbeiten wie bisher).

**Höhepunkte**
- **Bild im Bild:** Videoanrufe laufen auf iPhone/iPad im Bild-im-Bild-Fenster und auf dem Mac im Schwebefenster
  weiter, wenn man die App verlässt.
- **Bildschirm teilen:** den eigenen Bildschirm im Anruf zeigen, auf Wunsch zusammen mit der Kamera.
- **Videos im Chat:** Videos senden (optimiert oder im Original), abspielen ohne kompletten Download und speichern –
  Ende-zu-Ende verschlüsselt.
- **Gelesen und Online:** Haken für zugestellt/gelesen und Online-Status, beides in Einstellungen → Datenschutz
  abschaltbar.
- **Gerät übergeben und hinzufügen:** einen laufenden Anruf ohne Abbruch auf ein anderes eigenes Gerät holen oder ein
  weiteres Gerät dazunehmen.
- **Gruppenanrufe:** Anrufe als Raum mit mehreren Personen, mit Kachelansicht.
- **Android auf dem Stand von iOS und Web:** Datenbanken mit Ansichten, Editor mit „/“-Menü und neuen Blöcken,
  Papierkorb und Termine.
- **Zwei kritische Testrunden** auf allen Plattformen, mit vielen Korrekturen (u. a. Papierkorb auf iPhone/iPad).

### Neu – Saga 2.4: Medien und Mehrgeräte
Die neuen Funktionen brauchen Saga-Server 2.4. Mit 2.1-/2.3-Servern und Gegenstellen mit Saga 2.3 bleibt alles wie
bisher: Die Apps handeln die Fähigkeiten aus (Server, Gerät, Partnerserver) und blenden sonst aus.

#### Anruf-Grundlage (saga-call v3) und Bild im Bild (Etappen E0/E1)
**iOS/iPadOS/macOS:**
- **Bild im Bild (iPhone/iPad):** Ein Videoanruf läuft in einem kleinen, verschiebbaren Fenster weiter – beim
  Verkleinern („Zurück zur App“) und automatisch beim Wechsel in eine andere App. Gezeigt werden nur Video und Name,
  keine Chat-Inhalte. „Zurück“ im Fenster öffnet den Anruf wieder im Vollbild. Die eigene Kamera läuft weiter, wo iOS
  das für Videoanruf-Apps erlaubt; sonst pausiert sie und das Gegenüber sieht „Kamera aus“.
- **Schwebefenster (Mac):** Wird das Fenster „Anruf“ ins Dock gelegt oder ganz verdeckt – oder per Knopf
  „Bild im Bild“ oben links –, erscheint ein kleines Fenster über allen anderen (auch auf allen Schreibtischen und neben
  Vollbild-Apps) mit dem Bild des Gegenübers und den Knöpfen Stumm, Auflegen und „Zurück zum Anruf“. Größe und Ort
  bleiben erhalten.
- **Weniger Daten im Bild im Bild:** Das Gegenüber wird gebeten, ein kleineres Bild zu senden (≤ 300 kbit/s, halbe
  bzw. drittel Auflösung) – das spart Datenvolumen und Akku auf beiden Seiten. Ältere Apps ignorieren den Hinweis.
- **Bitrate je Verbindungsweg:** Alle 2 s wird der Weg geprüft (direkt, über Relais per UDP oder per TCP/TLS 443) und
  die Senderate angepasst (z. B. über TCP/TLS ≤ 800 kbit/s und 540p, Ton 24 kbit/s) – weniger Ruckeln und Einfrieren
  über den TURN-Server.
- **Netzwechsel ohne Abbruch:** Wechselt das Gerät zwischen WLAN und Mobilfunk oder bricht die Verbindung kurz weg,
  baut Saga sie per ICE-Restart neu auf („Verbindung wird neu aufgebaut …“) statt aufzulegen – sofern das Gegenüber
  Saga 2.4 nutzt. Mit Saga 2.3 und älter verhält sich ein Anruf genau wie bisher.
- **Technik (saga-call v3):** Signale tragen zusätzlich `pc`, `caps` und `n`; Neuverhandlung nach „Perfect
  Negotiation“ (gleichzeitige Angebote werden sauber aufgelöst) nur mit Gegenübern, die `reneg` melden; unbekannte
  Signaltypen werden ignoriert. Die Prüfung der Fingerabdrücke gilt auch für jede Neuverhandlung.
- **Leistung:** Bilder aus dem Hardware-Decoder werden für das PiP-Fenster nicht kopiert (geprüft in den Logik-Tests,
  rund 13 µs je Bild am Mac). Eine Messanleitung für den Akku steht in `ios/README.md` („Energie messen: Bild im
  Bild“); die Akku- und Wärmewerte werden auf echten Geräten gemessen.

**Android:**
**Bild-im-Bild (PiP):**
- Läuft ein Videoanruf (eigene Kamera oder Bild des Gegenübers), wird der Anruf beim Verlassen der App (Home,
  App-Wechsel) automatisch zu einem kleinen, verschiebbaren Fenster über anderen Apps (Android 12+ automatisch,
  Android 8–11 beim Verlassen). Zurück (Taste/Geste) und „Anruf minimieren“ führen mit Video ebenfalls ins PiP,
  ohne Video wie bisher in den Hintergrund mit der Leiste „Anruf läuft“.
- Das Fenster zeigt nur das Bild des Gegenübers (bzw. seinen Namen) im richtigen Seitenverhältnis – keine
  Chat-Inhalte. Knöpfe „Stummschalten“ und „Auflegen“ direkt im Fenster. Tippen vergrößert wieder zum Anruf.
- Schont Akku und Datenvolumen: Im PiP bittet die App das Gegenüber, sein Video zu verkleinern (höchstens
  300 kbit/s); beim Zurückkehren wieder volle Größe. Gegenstellen mit Saga 2.3 ignorieren das, es ändert sich dort nichts.
- PiP weggewischt: Der Anruf läuft weiter (Leiste „Anruf läuft“), aufgelegt wird nur mit „Auflegen“.

**Anrufe (Grundlage saga-call v3):**
- **Netzwechsel ohne Abbruch:** Wechselt das Telefon zwischen WLAN und Mobilfunk oder reißt die Verbindung kurz ab,
  baut die App die Verbindung neu auf (ICE-Restart, höchstens drei Versuche; kommt sie nach einem Abbruch nicht binnen
  20 s wieder, endet der Anruf wie bisher). Nur wenn beide Seiten Saga 2.4 nutzen und der Server es anbietet – mit
  älteren Apps bleibt alles wie bisher.
- **Bitrate passend zum Weg:** direkt bis 1,5 Mbit/s (720p), über das Relais bis 1,2 Mbit/s, über TURN auf Port 443
  (TCP/TLS) bis 800 kbit/s mit 540p und schmalerem Ton – weniger Ruckeln auf schwachen Verbindungen. Beide Seiten
  teilen sich ihren Weg mit; es gilt der schlechtere.
- **Auflegen** meldet eine 2.4-Gegenstelle sofort („bye“), ihr Anrufbildschirm schließt ohne Verzögerung.
- **Kamera mitten im Anruf einschalten:** Der Vordergrund-Dienst bekommt den Typ „Kamera“ jetzt vor dem Kamerastart.
  Bisher konnte die Kamera stoppen, wenn man nach dem Einschalten die App verließ.
- Neue Signaltypen späterer Versionen werden ignoriert. Neuverhandlungen tragen weiter den signierten
  DTLS-Fingerabdruck; ein anderer Fingerabdruck beendet den Anruf wie bisher als Sicherheitsfehler.
- Akku-Messung im PiP: Anleitung in `docs/android-pip-akku.md`.

**Linux:**
Gespräche laufen weiter im Browser. Mit einem 2.4-Server sagen Klingel-Leiste und
Mitteilung jetzt, was dort geht – Bild-im-Bild und, sobald der Server Bildschirm v2 kann, auch Bildschirm teilen (die
Leiste „… teilt den Bildschirm“ zeigt dann der Browser). Ältere Server: Hinweis wie bisher.

#### Bildschirm übertragen (Etappe E3)
**iOS/iPadOS/macOS:**
- **Bildschirm teilen:** Im verbundenen Anruf gibt es den Knopf „Bildschirm teilen“. Am Mac wählt man im
  Systemfenster einen Bildschirm, ein Fenster oder eine App (Freigabe nur für diese Sitzung, Saga selbst wird nicht
  mitgeteilt). Auf iPhone/iPad startet die Systemübertragung mit „Saga“ – der ganze Bildschirm, auch wenn man in
  andere Apps wechselt; das Bild wird dabei verkleinert (lange Kante höchstens 1920, bei Wärme 1280) und auf 10 Bilder
  je Sekunde begrenzt. Ton des Bildschirms wird nicht übertragen.
- **Bildschirm und Kamera zugleich:** Melden beide Seiten Saga 2.4 mit `screen2`, läuft der Bildschirm als eigene
  Videospur und die Kamera daneben weiter (≤ 300 kbit/s; über TCP/TLS-Relais pausiert sie mit Hinweis „Kamera pausiert
  (langsame Verbindung)“). Mit Saga 2.3 und älter ersetzt der Bildschirm wie bisher im Web das Kamerabild.
- **Empfang:** Der Bildschirm erscheint groß und ganz (nicht beschnitten), die Kamera klein daneben; Tippen auf das
  kleine Bild bzw. „Ansicht tauschen“ tauscht. Bild im Bild (iPhone/iPad) und das Schwebefenster (Mac) zeigen den
  Bildschirm. Bildschirme aus dem Web (2.3 und 2.4) werden erkannt.
- **Datenschutz:** Vor dem ersten Teilen ein Hinweis (alles in der Auswahl ist sichtbar, auch Mitteilungen und
  Passwörter; nichts wird aufgezeichnet oder gespeichert) mit „Nicht mehr anzeigen“. Während des Teilens eine rote
  Leiste „Du teilst deinen Bildschirm“ mit „Teilen beenden“, beim Gegenüber „… teilt den Bildschirm“. Teilen endet
  beim Auflegen und bei Verlust der Verbindung.
- **Leistung:** Bildschirm je Weg mit 2,5 / 1,8 / 1,2 Mbit/s und 15 / 15 / 8 Bildern je Sekunde, Auflösung bleibt
  (Text lesbar). Am Mac gehen die Bilder ohne Kopie an den Encoder; die iPhone-Erweiterung puffert nicht (verwirft
  statt zu stauen) und bleibt so unter ihrer Speichergrenze.
- **Technik:** Neue Erweiterung `HlidskjalfBroadcast` (iPhone/iPad, eigene App-ID `<App-ID>.broadcast` mit derselben
  App-Gruppe, siehe `ios/README.md`). Signale tragen `tracks`/`msid` (Rolle je m-Zeile), `state.screen_mid` und
  `screen_audio`; die Bildschirm-m-Zeile geht beim Ende auf `recvonly` und wird beim nächsten Teilen wiederverwendet.

**Android:**
- **Bildschirm teilen** im laufenden Anruf (neuer Knopf): ganzer Bildschirm oder – ab Android 14 – eine einzelne App.
  Android fragt jedes Mal selbst nach der Erlaubnis; vorher erklärt Saga einmalig, dass das Gegenüber alles in der
  Auswahl sieht (auch Mitteilungen, Passwörter, andere Chats) und nichts aufgezeichnet oder auf dem Server gespeichert
  wird („Nicht mehr anzeigen“ je Gerät).
- Während des Teilens oben eine rote Leiste „Du teilst deinen Bildschirm“ mit „Teilen beenden“; die Anruf-Mitteilung
  zeigt es ebenfalls. Das Teilen endet auch über „Teilen beenden“ in der Statusleiste, beim Auflegen und wenn die
  Verbindung verloren geht.
- **Mit Saga 2.4 auf beiden Seiten** läuft der Bildschirm als eigene Videospur neben der Kamera: Text bleibt scharf
  (Auflösung vor Bildrate, höchstens 1080p und 15 fps, über TURN/TCP 8 fps), die Kamera läuft daneben mit höchstens
  300 kbit/s weiter – über eine langsame TCP-Verbindung pausiert sie („Kamera pausiert (langsame Verbindung)“). Die
  Bildschirm-Spur wird beim nächsten Teilen wiederverwendet, der Verbindungsaufbau wächst nicht.
- **Mit älteren Gegenstellen** (Saga 2.1–2.3) ersetzt der Bildschirm wie bisher im Web die Kamera – Teilen
  funktioniert also mit jeder Gegenstelle.
- **Systemton** (Android 10+): Ton von Videos/Spielen wird in die vorhandene Tonspur gemischt, wo die App es erlaubt;
  „Stumm“ schaltet dann nur das Mikrofon. Der Anrufton selbst wird nie erfasst (kein Echo).
- **Empfang:** Teilt das Gegenüber, ist sein Bildschirm groß und vollständig zu sehen, seine Kamera klein daneben;
  Tippen auf das kleine Bild bzw. „Ansicht tauschen“ tauscht. Rote Leiste „… teilt den Bildschirm“. Im Bild-im-Bild
  ist immer der Bildschirm zu sehen. Kamera und Bildschirm werden über die signierte Zuordnung der Spuren (`tracks`,
  `screen_mid`) erkannt, nicht über die Reihenfolge.
- Vordergrund-Dienst: Typ „mediaProjection“ wird erst nach der Erlaubnis ergänzt (Pflicht ab Android 14) und nach dem
  Teilen wieder entfernt. Bei hoher Gerätetemperatur nur noch 5 fps.

**Linux:**
Anrufe laufen im Browser; die Klingel-Leiste weist auf Bildschirm teilen hin (siehe oben).

#### Gelesen-Bestätigungen und Online-Status
**iOS/iPadOS/macOS:**
- **Haken wie gewohnt:** An eigenen Nachrichten ⏳ wird zugestellt (Chats über Servergrenzen) → ✓ zugestellt → ✓✓
  gelesen; haben alle gelesen, sind die Haken blau. In Gruppen steht neben ✓✓ die Zahl der Lesenden, Tippen auf die
  Haken bzw. „Gelesen von …“ im Kontextmenü zeigt Namen und Zeit – mit dem Hinweis, dass Personen mit abgeschalteten
  Bestätigungen dort nicht erscheinen.
- **Online-Status:** Im Kopf eines Direkt-Chats „online“ bzw. „zuletzt online vor 5 Minuten“ (iPhone/iPad unter dem
  Namen, Mac als Untertitel), in der Chat-Liste ein grüner Punkt am Bild.
- **Einstellungen → Datenschutz:** „Gelesen-Bestätigungen senden“ und „Online-Status zeigen“, standardmäßig an, getrennt
  abschaltbar und gegenseitig (wer etwas abschaltet, sieht es bei anderen auch nicht). Änderungen auf einem Gerät gelten
  sofort auf allen (`chat.privacy`).
- **Ende-zu-Ende:** Jede Bestätigung („gelesen bis Nachricht n“) signiert dieses Gerät; sie wird je anderem Mitglied für
  dessen Backup-Schlüssel versiegelt (saga-chat v1 lokal, v2 über Servergrenzen). Empfangene Bestätigungen werden nur
  gezählt, wenn sie von einem geprüften Gerät der Person stammen und an Chat und Namen gebunden sind. Der Server sieht
  nur, dass es eine Bestätigung gibt.
- **Sparsam:** Bestätigt wird erst, wenn die Nachricht auf dem Bildschirm war, die App vorne ist und der Chat offen –
  höchstens eine je Chat und 2 s (gebündelt). Der Online-Status wird nur für die sichtbare Liste bzw. den offenen Chat
  abonniert (alle 60 s erneuert, im Hintergrund abgemeldet); Live-Ereignisse `chat.receipt` (auch gebündelt mit
  `more`) und `chat.presence` aktualisieren ohne Neuladen.
- **Kompatibel:** Server ohne diese Funktion (bis 2.3) und Chats mit 2.3-Servern (`receipts_ok`/`online_ok`): alles
  ausgeblendet, wie bisher. Texte in Deutsch, Englisch, Spanisch, Russisch und Thai.
- **Tests:** Logik-Tests (`ios/Tests/Logic/ReceiptTests.swift`: Fähigkeiten, Gegenseitigkeit, fällige Bestätigung,
  Haken-Zustände, „Gelesen von“, Abo-Lebenszyklus) und die Testvektoren `tests/vectors/receipts.json` des Servers
  (Kopie `ios/Tests/vectors/receipts.json`) in `ios/Tests/ChatVectors`.

**Android:**
- **Haken wie bei WhatsApp** an eigenen Nachrichten: ⏳ wird zugestellt → ✓ zugestellt → ✓✓ gelesen (farbig).
  In Gruppen ✓✓ farbig, wenn alle gelesen haben, sonst ✓✓ mit Zähler; Antippen der Haken bzw. langes Drücken →
  „Info“ öffnet „Gelesen von“ mit Namen und Zeit (Hinweis: Wer Gelesen-Bestätigungen abgeschaltet hat, erscheint
  dort nicht).
- **Online-Status:** Im Kopf eines Direkt-Chats „online“ bzw. „zuletzt online vor …“ (5-Minuten-Raster), in der
  Chatliste ein grüner Punkt am Profilbild. Nur für Chat-Partner.
- **Einstellungen → Datenschutz:** „Gelesen-Bestätigungen senden“ und „Online-Status zeigen“, standardmäßig an,
  getrennt schaltbar und gegenseitig – wer etwas abschaltet, sieht es bei anderen auch nicht. Änderungen auf einem
  anderen Gerät gelten sofort.
- **Ende-zu-Ende:** Eine Bestätigung ist vom Gerät signiert und je anderem Mitglied für dessen Backup-Schlüssel
  versiegelt (lokal saga-chat v1, über Servergrenzen v2); der Server sieht nur, dass es eine gibt. Beim Empfang
  wird geprüft, dass Gerät und Signatur zur Person gehören. Geprüft mit `tests/vectors/receipts.json`.
- Gesendet wird erst, wenn die Nachricht wirklich auf dem Bildschirm zu sehen war und die App im Vordergrund ist –
  gebündelt, höchstens eine je Chat und 2 s.
- **Akku:** Der Online-Status wird nur für die sichtbare Chatliste bzw. den offenen Direkt-Chat abonniert (alle 60 s
  erneuert) und im Hintergrund sofort abgemeldet.
- Ältere Server bzw. Gegenstellen mit Saga 2.3: Haken, Online-Status und Schalter bleiben ausgeblendet.

**Linux:**
**Haken wie bei WhatsApp:** Eigene Nachrichten zeigen ⏳ (wird zugestellt), ✓ (zugestellt) und ✓✓ in Akzentfarbe
(gelesen). In Gruppen steht neben ✓✓ die Zahl der Lesenden, bis alle gelesen haben; ein Klick auf den Haken (oder
„Gelesen von …“ im Nachrichtenmenü) zeigt, wer wann gelesen hat – mit dem Hinweis, dass Personen mit abgeschalteten
Bestätigungen dort nicht erscheinen. Bestätigungen sind Ende-zu-Ende: vom Gerät signiert und je Mitglied für dessen
Backup-Schlüssel versiegelt (saga-chat v1 lokal, v2 über Servergrenzen); die App prüft jede empfangene Bestätigung
gegen die geprüften Geräte der lesenden Person und verwirft alles andere. Geprüft gegen `tests/vectors/receipts.json`.

**Nur was du wirklich siehst:** Die App bestätigt eine Nachricht erst, wenn das Fenster aktiv, der Chat offen und die
Nachricht im sichtbaren Bereich ist (auch nach dem Scrollen oder wenn das Fenster wieder aktiv wird) – gebündelt,
höchstens eine Bestätigung je Chat und zwei Sekunden, nachgezogen statt verworfen. Nicht bei Nachrichtenanfragen,
schreibgeschützten Chats oder wenn der andere Server es noch nicht kann.

**Online-Status:** Im Kopf eines Direkt-Chats steht „online“ bzw. „zuletzt online vor 5 Minuten“, in der Chat-Liste
zeigt ein grüner Punkt am Bild, wer gerade online ist. Abonniert wird nur, was sichtbar ist (offener Direkt-Chat,
Direkt-Chats der Liste; nicht bei minimiertem Fenster), alle 60 Sekunden erneuert und beim Verlassen abgemeldet.

**Datenschutz-Schalter:** Einstellungen → Chats → „Datenschutz“ mit „Gelesen-Bestätigungen senden“ und „Online-Status
zeigen“ – standardmäßig an, getrennt schaltbar und gegenseitig: Wer etwas abschaltet, sendet es nicht und sieht es bei
anderen auch nicht. Änderungen auf anderen Geräten übernimmt die App live. Server vor 2.4: alles bleibt ausgeblendet,
der Lese-Zeiger funktioniert wie bisher. Texte in Deutsch, Englisch, Spanisch, Russisch und Thai.

#### Videos im Chat (Etappe E2)
**iOS/iPadOS/macOS:**
- **Videos senden:** In der Fotos-Auswahl (jetzt Bilder und Videos) und unter „Datei“ lassen sich Videos anhängen. Sie
  werden nie ganz in den Speicher geladen, sondern als Datei übernommen. Das Gerät erzeugt Poster (Bild bei 1 s, längste
  Seite 320 px, JPEG ≤ 30 KB, als Vorschaubild mit eigenem Schlüssel), Dauer und Abmessungen.
- **„Optimiert (720p)“ oder Original:** Am Anhang wählbar; auf dem iPhone ist „Optimiert (720p)“ Standard
  (`AVAssetExportSession`, Preset 1280×720, `moov` vorn). Es läuft höchstens ein Export gleichzeitig, bei einem zu warmen
  Gerät pausiert er.
- **Große Videos (saga-file/v2):** Bis zur Grenze `file_max` des Servers (Standard 10 MB) bleibt alles wie bisher (v1).
  Größere Videos werden blockweise verschlüsselt (256 KiB je Block, XChaCha20-Poly1305) und in Teilen zu höchstens
  8 MiB hochgeladen – per `URLSession` im Hintergrund, mit sichtbarem Fortschritt über dem Eingabefeld und Abbrechen.
  Nach einem Netzabbruch oder Neustart geht der Upload an der Stelle weiter, an der der Server steht (`HEAD`).
  Schlüssel, Präfix, Datei und Upload-Kennung liegen bis zum Senden im Schlüsselbund. Der Text der Nachricht reist mit
  dem ersten Video.
- **Abspielen:** Im Verlauf steht nur das Poster mit Dauer und Abspiel-Symbol (lazy geladen, kein Player je Zelle).
  Erst beim Antippen startet ein gemeinsamer Player (`AVPlayer` mit eigenem Schema und Resource-Loader): Er holt nur die
  Blöcke, die er braucht (Range mit Medien-Token, bei `401` ein neues), entschlüsselt sie einzeln und kann sofort spulen.
  Der Klartext kommt nie auf die Platte. Der Ciphertext liegt in einem eigenen Cache (512 MB, die am längsten nicht
  benutzten Teile fallen zuerst heraus). Bild im Bild geht, im Mobilfunk startet ein Video erst auf Tippen.
- **Speichern:** Auf iPhone/iPad „In Fotos sichern“ (nur Hinzufügen) bzw. „In Dateien sichern“, am Mac „Sichern …“. Die
  Entschlüsselung läuft als Datenstrom in die Datei, eine temporäre Kopie wird sofort wieder gelöscht.
- **Kompatibel:** v1-Anhänge (auch kleine Videos) funktionieren wie bisher. Server ohne `file2` (bis 2.3) bzw. Chats mit
  einem 2.3-Partnerserver (`big_files: false`): Videos über `file_max` werden mit Hinweis abgelehnt. Anhänge in einem
  neueren Format zeigen „Mit einer neueren Saga-Version öffnen“. „Erneut senden“ (über Servergrenzen) kopiert große
  Videos als Datenstrom. Texte in Deutsch, Englisch, Spanisch, Russisch und Thai.
- **Tests:** Testvektoren `tests/vectors/file_v2.json` (Kopie `ios/Tests/vectors/file_v2.json`) in `ios/Tests/ChatVectors`,
  dazu ein Datenstrom-Test mit 500 MB (Speicher konstant). Logik-Tests (`ios/Tests/Logic/VideoTests.swift`): Kopf/AD/Nonce,
  Block- und Range-Zuordnung, Upload-Teile und -Fortsetzung, Antworten des Servers, Grenzen, Cache-Grenze, 500-MB-Strom.

**Android:**
- **Videos senden:** Anhängen → „Video“ (oder jede Datei vom Typ Video). Standard ist **„Optimiert 720p“**
  (Media3 Transformer, H.264 ~2,5 Mbit/s, lange Seite höchstens 1280 px, nie hochskaliert); „Original“ ist je Video
  wählbar. Poster (Bild bei 1 s bzw. 10 % der Dauer, ≤ 320 px, ≤ 30 KB), Dauer, Abmessungen und Drehung erzeugt das
  Handy selbst; das Poster geht wie Vorschaubilder als eigener v1-Anhang mit eigenem Schlüssel hoch.
- **Hochladen im Hintergrund** (WorkManager, mit Mitteilung „Video wird hochgeladen“, Fortschritt und Abbrechen – auch
  im Chat über dem Eingabefeld). Jedes Video wird eine eigene Nachricht. Bis 10 MB wie bisher (v1), darüber im neuen
  Format **saga-file/v2**: blockweise verschlüsselt als Datenstrom, Upload in Teilen, **fortsetzbar** nach Netzabbruch
  oder App-Neustart (Stand per `HEAD`, auch mitten im Block; Schlüssel und Upload-Kennung bis zum Senden im
  geschützten Speicher). Höchstens ein Export gleichzeitig, bei Überhitzung wird gewartet.
- **Abspielen ohne Komplett-Download:** Media3 ExoPlayer mit eigener DataSource – holt nur die nötigen Blöcke per
  Range mit Medien-Token, entschlüsselt je Block im Speicher (nie Klartext auf der Platte), Spulen sofort. Ein
  gemeinsamer Player je Unterhaltung, an Ort und Stelle oder im Vollbild; beim Wegscrollen wird er freigegeben.
  Ciphertext-Cache auf der Platte (512 MB, LRU, getrennt vom Bildcache), geleert beim Abmelden und „Neu beginnen“.
- **In der Galerie speichern** (Filme/Saga, ab Android 10 ohne Speicherrecht; Android 8/9 „Speichern unter“) –
  entschlüsselt als Datenstrom, auch für Videos mit mehreren hundert MB.
- **Chatliste flüssig mit vielen Videos:** nur das Poster (lazy über den vorhandenen Bild-Loader) mit Dauer und
  Abspiel-Symbol, nie ein Player je Zelle.
- **Kompatibel:** v1-Anhänge unverändert. Server ohne saga-file/v2 (2.3): Videos über 10 MB werden mit Hinweis
  abgelehnt; Chats mit einem 2.3-Server (`big_files: false`) nur bis 10 MB. Grenzen (`file_max`, `video_max`,
  `upload_part`) kommen vom Server. Anhänge in einem neueren Format zeigen „Mit einer neueren Saga-Version öffnen“.
  Erneut senden (nicht zugestellte Nachricht) kopiert große Videos in Teilen statt ganz im Speicher.
- Geprüft mit `tests/vectors/file_v2.json` (Kopf, AD/Nonce, Blöcke, SHA-256, Ablehnungen, Bereiche) sowie Tests für
  Fortsetzen des Uploads, Range-/Blockzuordnung, Cache-Grenze und konstanten Speicher bei 640 MB.

**Linux:**
**Senden in Original-Qualität:** Videos (Dateiauswahl oder Zwischenablage) erscheinen im Verlauf mit Poster, Dauer
und Abspiel-Symbol. Poster (Bild bei 1 s bzw. 10 %, 320 px, JPEG ≤ 30 KB), Dauer, Abmessungen und Drehung erzeugt die
App per GStreamer (Discoverer); das Poster geht wie ein Vorschaubild als eigener v1-Anhang hoch, damit es auch ältere
Apps zeigen. Optional „Optimiert 720p“ (H.264 mit x264enc oder openh264enc, AAC, `moov` vorn) – nur wenn die Encoder
vorhanden sind; sonst wird immer das Original gesendet. Zu große Videos lassen sich dann nur verkleinert senden.

**Große Videos (saga-file/v2):** Bis zur Anhang-Grenze des Servers (10 MB) wie bisher, darüber nur im neuen Format:
blockweise verschlüsselt (256 KiB), als Datenstrom aus der Datei erzeugt und in Teilen hochgeladen – mit Fortschritt
im Anhang und „Hochladen abbrechen“. Nach einem Netzabbruch geht es am Upload-Offset weiter (auch mitten im Block);
Schlüssel, Präfix, Pfad und Upload-Kennung liegen bis zum Senden im Schlüsselbund (sonst in einer 0600-Datei), sodass
erneutes Senden derselben Datei auch nach einem Neustart fortsetzt. Grenzen kommen vom Server (`/api/chat/me` →
`limits`). Server ohne `file2` (2.3) bzw. Gegenüber ohne große Dateien: Videos über 10 MB werden mit Hinweis abgelehnt.

**Abspielen mit Spulen, ohne Komplett-Download:** Antippen öffnet den Player (Gtk.Video mit eigenem GStreamer-Strom,
ohne GL-Zwang). Er liest über einen lokalen Proxy nur auf 127.0.0.1 (zufälliger Port, 128-Bit-Token je Wiedergabe);
die App holt dafür nur die benötigten Blöcke per Range mit Medien-Token und entschlüsselt sie einzeln – Klartext
landet nie auf der Platte. Ciphertext-Zwischenspeicher 512 MB (LRU, getrennt vom Bildspeicher, beim Abmelden und Chat
löschen geleert). In der Chatliste nur Poster (erst wenn sichtbar), nie ein Player. Fehlt GStreamer oder ein Codec:
Hinweis „Herunterladen und extern abspielen“ mit Speichern-Knopf.

**Speichern** per Dateidialog, entschlüsselt als Datenstrom (Block für Block, nie ganz im Speicher). Anhänge in einem
neueren Format zeigen „Mit einer neueren Saga-Version öffnen“. v1-Anhänge funktionieren unverändert. Tests:
Krypto-Vektoren (`tests/vectors/file_v2.json`), Range und Blockzuordnung, Fortsetzen, Zwischenspeicher, gleichbleibender
Speicher beim Hoch- und Herunterladen. Texte in Deutsch, Englisch, Spanisch, Russisch und Thai.

#### Gerät hinzufügen/übergeben und Gruppenanrufe als Mesh (Etappen E4/E5)
**iOS/iPadOS/macOS:**
- **Raum statt Paar:** Ein Anruf hat jetzt je anderem Gerät eine eigene Verbindung (Mesh, `pc` = sortiertes Paar der
  Geräte-IDs). Perfect Negotiation, ICE-Neustart, Bildschirm (Betriebsart A/B je Verbindung, eine später hinzukommende
  Verbindung bekommt den laufenden Bildschirm), Bitrate und die DTLS-Prüfung gelten je Verbindung. Ein 1:1-Anruf läuft
  genau wie bisher. Die App meldet `multi` (nur mit einem Server mit `reneg` und `multi`) in den signierten `caps` und
  per `PUT /api/calls/caps`.
- **Leiste „Anruf läuft auf <Gerät>“:** Läuft ein Anruf auf einem anderen eigenen Gerät, zeigen die anderen eigenen
  Geräte oben eine Leiste mit **Hinzufügen** (Begleitgerät: Mikrofon aus, Wiedergabe stumm, Kamera aus – ohne Frage nach
  dem Mikrofon) und dem eigenen Knopf **Hierher übernehmen**. Kann ein Gerät nicht beitreten, steht dort „Braucht
  Saga 2.4“ bzw. „Der Anruf ist voll“.
- **Hierher übernehmen ohne Abbruch:** Das neue Gerät verbindet sich still mit allen, schaltet dann Ton und Mikrofon ein
  und sagt dem alten Gerät Bescheid (`state.ready` + `replaces`); das alte schaltet sofort ab, verabschiedet sich
  (`bye`, `handover`) und verlässt den Anruf („Anruf auf <Gerät> übernommen“). Klappt es nicht in 15 s, läuft der Anruf
  auf dem alten Gerät weiter. Ein Begleitgerät übernimmt mit demselben Knopf im Anruf. Legt man im 1:1 am Hauptgerät
  auf, endet der Anruf für alle – zum Weitermachen erst übernehmen (Hinweis am Begleitgerät).
- **CallKit:** Beitreten und Übernehmen erscheinen als laufender Anruf; das abgebende Gerät meldet „anderswo
  angenommen“. Ein Gruppenanruf klingelt nicht weiter, sobald ein eigenes Gerät beigetreten ist bzw. die Einladung auf
  einem anderen Gerät abgelehnt wurde (`call.roster`, `call.state declined`). VoIP-Mitteilungen der Art `call.group`
  klingeln wie Anrufe.
- **Gruppenanrufe** in Gruppen-, freien und Seiten-Chats (Knöpfe „Gruppenanruf“/„Gruppen-Videoanruf“, nur wenn der
  Server `chat.call.group` meldet – über Servergrenzen nur, wenn alle beteiligten Server `calls3` können): Erst allein
  („Klingelt bei den anderen …“), alle anderen klingeln und treten bei bzw. lehnen ab; große Gruppen klingeln nicht,
  dort steht nur „Gruppenanruf läuft · n Geräte – Beitreten“. Läuft schon einer, tritt der Knopf bei.
- **Kachelansicht:** 2×2 auf dem iPhone, auf iPad und Mac ab fünf Geräten drei Spalten; der Sprecher (Pegel der
  empfangenen Tonspur) ist grün umrandet. Ein 1:1 mit stillem Begleitgerät bleibt Einzelansicht. Ton eigener Geräte wird
  nie abgespielt. Bild im Bild bzw. das Schwebefenster zeigt in Gruppen den aktiven Sprecher.
- **Mesh-Grenzen und Bitrate:** höchstens 4 Geräte mit Video bzw. 6 nur mit Ton (der Admin kann nur senken); ab drei
  Endpunkten Mesh-Werte je Strom (600/500/350 kbit/s, ≤ 540p bzw. 360p15). Die Ansicht zeigt „n von höchstens N Geräten“
  und Personen ohne Saga 2.4.
- **Sicherheit:** Angebote neuer Geräte werden nur angenommen, wenn das Gerät in der Liste des Servers **und** in der
  signierten Geräteliste seiner Person steht (eigene Geräte gegen den eigenen Identitätsschlüssel); sonst „Unbekanntes
  Gerät von `<Name>` abgelehnt“. Jede Verbindung zeigt Person und Gerät. Teilnehmerlisten mit Stand – eine ältere Liste
  überschreibt keine neuere.
- **Tests:** `ios/Tests/Logic/CallRoomTests.swift` (Teilnehmerliste/Stand, Mesh-Paare, Grenzen, Begleitgerät,
  Übernahme-Zustandsmaschine, Mesh-Bitrate, Leiste, Gruppen-Knopf, Sprecher, Geister-Gerät). Texte in Deutsch,
  Englisch, Spanisch, Russisch und Thai.

**Android:**
- **Anruf als Raum:** je Gerätepaar eine eigene PeerConnection (`pc` = sortiertes Paar der Geräte), DTLS-SRTP je Paar
  mit signierten Fingerabdrücken – Ende-zu-Ende wie bisher, der Server sieht keine SDP. Neuverhandlung (Perfect
  Negotiation), ICE-Restart, Bild-im-Bild-Wunsch und Bildschirm (Betriebsart A/B) laufen je Verbindung; eine später
  hinzukommende Verbindung bekommt den laufenden Bildschirm. Signale gehen wie bisher über den eigenen Server
  (föderiert sternförmig über den führenden Server). Das Gerät meldet `multi` (nur, wenn der eigene Server `reneg` und
  `multi` kann) in den signierten `caps` und per `PUT /api/calls/caps`.
- **Leiste „Anruf läuft auf <Gerät>“** auf anderen eigenen Geräten mit **Hinzufügen** und **Hierher übernehmen**;
  Gruppenanruf ohne eigenes Gerät: „Gruppenanruf läuft · Geräte: n“ mit **Beitreten**. Geht es nicht, steht der Grund
  da („braucht Saga 2.4“, „Der Anruf ist voll“).
- **Begleitgerät:** tritt ohne Mikrofon, ohne Ton und ohne Kamera bei (es fragt nicht nach dem Mikrofon); eigene Knöpfe
  „Ton an/aus“ und **„Hierher übernehmen“**. Ton eigener Geräte wird nie abgespielt.
- **Übernahme ohne Abbruch:** das neue Gerät verbindet sich still mit allen, schaltet erst dann Mikrofon und Ton an
  und meldet `state.ready` an das alte Gerät; das alte schweigt sofort, schickt `bye` (`handover`), verlässt den Anruf
  und zeigt „Anruf auf <Gerät> übernommen“. Klappt es nicht binnen `handover_s` (15 s), bleibt der Anruf auf dem alten
  Gerät. Im 1:1 beendet Auflegen am Hauptgerät den Anruf für alle; ein Begleitgerät verlässt ihn nur selbst.
- **Klingeln:** das zweite eigene Gerät hört auf zu klingeln, sobald eines angenommen hat bzw. (Gruppe) sobald die
  Teilnehmerliste ein eigenes Gerät zeigt oder die Einladung anderswo abgelehnt wurde.
- **Gruppenanrufe** in Gruppen-, freien und Seiten-Chats (Knopf nur, wenn der Server `chat.call.group` meldet):
  Klingeln für alle Mitglieder (`call.invite`, Mitteilung `call.group`; große Gruppen still), Beitreten, Verlassen.
  **Kachelansicht** mit Name und Gerät, der aktive Sprecher (Pegel der empfangenen Tonspur) ist hervorgehoben; im
  Bild-im-Bild läuft der aktive Sprecher. Ab drei Geräten Mesh-Bitrate je Strom (600/500/350 kbit/s, ≤ 540p bzw.
  360p15, `want: small` 200 kbit/s). Anzeige „Geräte: n von m“ und Personen ohne Saga 2.4.
- **Grenzen:** höchstens 4 Geräte mit Video bzw. 6 nur Ton (eigene Zusatzgeräte zählen mit); der Admin kann nur senken.
- **Teilnehmerliste mit Stand (`rv`):** eine ältere Liste überschreibt keine neuere; nur Live-Ereignisse, `bye` und
  `alive` (`leg: "left"`) trennen Verbindungen. Unbekannte Geräte (nicht in der signierten Geräteliste der Person)
  werden abgelehnt und angezeigt.
- **Kompatibel:** mit 2.1/2.3-Servern und -Geräten bleibt alles 1:1 wie bisher (ohne `multi` keine Raumfunktionen).
- Tests: Teilnehmerliste/rv, Mesh-Paare, Grenzen, Begleitgerät, Übernahme, Bitrate im Mesh, Sprecher, Leiste.

**Linux:**
- **Gruppenanrufe klingeln:** Die App behandelt `call.invite` (und Push `call.group`): Leiste und Mitteilung „Gruppenanruf
  in `<Gruppe>`“ bzw. „`<Name>` hat einen Gruppenanruf gestartet“ mit **Beitreten (im Browser)** (`/chats#join-<id>-member`,
  bei Video auch „Nur Ton“) und **Ignorieren**. Große Gruppen (`silent`) klingeln nicht, dort steht nur „Gruppenanruf
  läuft“. Das Klingeln endet, sobald ein eigenes Gerät in der Teilnehmerliste steht (`call.roster`), die Einladung
  anderswo abgelehnt wurde (`call.state declined`) oder der Anruf endet; „aktiv“ (zwei sind dabei) beendet es nicht.
  Ein beim Start laufender Gruppenanruf mit offener Einladung klingelt ebenfalls (`GET /api/calls/active`).

### Neu – Android 2.4: Datenbanken, Editor, Seiten und Termine

#### Datenbanken: Ansichten, Filter und Bearbeiten
**Android:**
- **Ansichten wie im Web und auf iOS:** Tabelle (Spalten waagrecht scrollbar, Gruppen), Board (Spalten nach einer
  Auswahl-Eigenschaft, Karten per Menü oder Bedienungshilfen-Aktion „Verschieben nach …“ in eine andere Spalte),
  Liste (Häkchen direkt antippbar), Galerie (Titelbild bzw. erstes Bild der Seite) und Kalender (Monat, Tag antippen
  zeigt seine Einträge, „Neuer Eintrag am …“). Gespeicherte Ansichten wie „Offen“ zeigen genau ihre Filter und ihre
  Sortierung; die zuletzt gewählte Ansicht bleibt je Datenbank gemerkt.
- **Ansichten anlegen, umbenennen, löschen, Layout wechseln**, Gruppierung bzw. „Spalten nach“/„Datum aus“ wählen und
  Eigenschaften ein-/ausblenden. **Filter** (alle Operatoren des Webs: enthält, ist, =, >, <, am/vor/nach, heute,
  diese Woche, diesen Monat, leer, angehakt …) und **Sortierung** (bis zu drei Stufen) bearbeiten; gespeichert wird im
  Schema mit `srev`, sodass nichts verloren geht, was jemand anderes inzwischen angelegt hat. Gesperrte Datenbanken und
  Rolle „Lesen“/„Kommentieren“ zeigen alles, ändern aber nichts.
- **Neue Einträge** mit „Neuer Eintrag“, in einer Board-Spalte oder an einem Kalendertag; Werte aus dem Filter der
  Ansicht werden übernommen („Status ist Offen“ → Status = Offen). Der neue Eintrag öffnet sich als Seite.
- **Eigenschaften bearbeiten**, alle Typen des Servers: Text, Zahl (Eingabe in der Schreibweise der Sprache wie im
  Web), Auswahl und Mehrfachauswahl (mit Suche und „… anlegen“ für neue Optionen), Datum, Häkchen, URL, Relation
  (Einträge der Ziel-Datenbank suchen); „Berechnet“, „Erstellt“ und „Zuletzt bearbeitet“ werden angezeigt. Das geht
  in Tabelle/Liste/Board und auf der Seite eines Eintrags (bisher nur lesbar).
- **Offline und Konflikte wie bei Seiten:** Werte gelten sofort; ohne Netz bleiben sie in einer Warteschlange auf dem
  Gerät (je Konto, übersteht Neustarts) und werden nachgeholt, sobald der Server erreichbar ist. Der Server führt
  Werte je Eigenschaft zusammen – Änderungen anderer an anderen Eigenschaften bleiben erhalten. Lehnt der Server einen
  Wert ab (z. B. Option inzwischen gelöscht), erscheint eine Meldung und der Stand des Servers. Ohne Netz zeigt jede
  Ansicht ihren letzten bekannten Stand („Offline – zuletzt bekannter Stand“); der Zwischenspeicher wird beim
  Abmelden gelöscht. Live-Änderungen anderer Geräte laden die Ansicht neu.
- **Große Datenbanken:** Filter, Sortierung, Suche und Gruppen wendet der Server an (`/rows` mit `view`, `filters`,
  `sorts`, `q`, `group`, `limit`/`offset`, `tz`); die App lädt 100 Zeilen je Seite (Board: 50 je Spalte, Kalender: nur
  der angezeigte Monat) und beim Scrollen nach – nie alle 1000 auf einmal. Die Zeilen stehen direkt in der Liste der
  Seite (LazyColumn, keine verschachtelten Listen). Ältere Server ohne diese Parameter liefern alle Zeilen; dann
  filtert und sortiert die App selbst genau wie das Web (1000 Zeilen lokal in wenigen Millisekunden, Unit-Test).
- **Barrierefreiheit, hell/dunkel, Tablet:** Zellen werden als „Eigenschaft: Wert“ vorgelesen, Häkchen als
  Kontrollkästchen, Gruppen- und Spaltenköpfe als Überschriften; Datenbank-Seiten nutzen auf Tablets die volle Breite
  (Galerie mit vier Spalten). Texte in Deutsch, Englisch, Spanisch, Russisch und Thai.

#### Editor, Seiten und Termine
**Android:**
- **„/“-Menü im Editor:** „/“ am Anfang eines Absatzes öffnet das Block-Menü mit Suche (auch Suchwörter auf
  Deutsch, Englisch, Spanisch, Russisch und Thai), Return nimmt den ersten Treffer. „+“ in der Werkzeugleiste zeigt
  dieselbe Liste: Text, Überschrift 1–4, Listen, Zitat, Hinweis, Ausklappbar, Code, Trenner, Bild, Bild aus Immich,
  Tabelle, 2 oder 3 Spalten, Datei, Einbetten (Video/Link), Verweis auf Seite, Unterseite, Datenbank, verknüpfte
  Datenbank, Aufgaben, Kalender und Nextcloud-Datei – jeweils nur, wo Server, Rolle und Verbindungen es erlauben.
- **Neue Blöcke:** Bild aus Galerie oder Kamera (hochladen, Bildunterschrift, „Volle Breite“, „Klein mit
  Hintergrund“, „Rahmen“), **Tabelle** (Zellen bearbeiten, Zeilen/Spalten einfügen und löschen, Kopfzeile),
  **Spalten** (2/3, „+ Block“ je Spalte; beim Verringern wandern die Blöcke in die letzte Spalte, nichts geht
  verloren), Datei als Karte, Aufgaben- und Kalender-Block mit Inhalt auf eigenen Seiten.
- **Block löschen mit „Rückgängig“:** Der Block kommt unverändert an dieselbe Stelle zurück.
- Fremde und unbekannte Blöcke bleiben weiter unverändert erhalten (Tests: Round-Trip aller Blocktypen, Tabelle,
  Spalten, „/“ auf großen Seiten). Nach einem Trenner landet der nächste neue Block dahinter (vorher davor).
- **Seiten verschieben** (Seitenmenü und Langdruck in der Seitenleiste): Ziel im Baum mit Suche, auch auf die oberste
  Ebene. Geteilte Seiten mit Rolle „Bearbeiten“ lassen sich innerhalb ihres geteilten Bereichs verschieben; vor dem
  Verschieben in eine geteilte Seite fragt die App nach (Freigaben ändern sich).
- **Papierkorb** in der Seitenleiste: gelöschte Seiten ansehen (mit Unterseiten und Frist), wiederherstellen,
  endgültig löschen und leeren – jeweils mit Rückfrage.
- **Termine anlegen, bearbeiten und löschen** (CalDAV über den Server wie im Web): Titel, ganztägig, Beginn/Ende,
  Kalender, Ort, Beschreibung. Serientermine und nur lesbare Kalender bleiben nur lesbar.
- **Eigene Lesezeichen** unter „Dienste“ anlegen, bearbeiten (lange drücken) und löschen.
- **Leistung:** Seiten mit 500 Blöcken bleiben flüssig – beim Tippen wird nur der geänderte Block neu aufgebaut
  (unveränderte Blöcke bleiben dieselben Objekte, geprüft im Unit-Test).

### Behoben – Testrunde 2.4

#### Alle Apps (Server-Änderungen der Testrunde)
- **Anmeldenamen anderer Konten werden nie mehr gezeigt** (wie im Web, Server 2.4): Personensuche beim Teilen und für
  Chats, Freigaben (auch geerbte), Mitgliederliste und „Person hinzufügen“ zeigen nur Anzeigename bzw. öffentlichen
  Namen; die Zeile darunter sagt „Person“, „Person auf diesem Server“ oder „hat Chats noch nicht eingerichtet“. Der
  Server liefert für andere Konten einen pseudonymen Handle (`~…`), die Apps reichen ihn unverändert weiter
  (Freigabe ändern/entfernen, Chat anlegen, Mitglied hinzufügen); Mitglieder werden über das neue Feld `members[].ref`
  mit Suchtreffern abgeglichen. Schlüssel, Signaturen und Sicherheitsnummern bleiben am Anmeldenamen (Chats v1,
  saga-call v1); ältere Server funktionieren wie bisher.
- **iOS/iPadOS/macOS und Android: „Hinzufügen“ und „Hierher übernehmen“ mit einem während des Anrufs gekoppelten
  Gerät:** Die Gegenstelle kannte dessen Schlüssel noch nicht (Schlüssel der Person zwischengespeichert, Android bei
  Personen anderer Server) und lehnte es als „Unbekanntes Gerät“ ab. Fehlt ein Gerät, holen die Apps die signierte
  Geräteliste jetzt einmal frisch, prüfen sie und verbinden erst dann – sonst wie bisher ablehnen.
- Tests: `ios/Tests/Logic/HandlesTests.swift`, `android/…/HandlesTest.kt`, `linux/tests/test_handles.py`.

#### Alle Apps – Server-Vertrag nach der zweiten Runde
- **Chat-Schlüssel nur für Chat-Partner:** `GET /api/chat/keys` liefert ab Server 2.4 nur noch die eigenen Schlüssel und
  die von Personen mit gemeinsamem Chat, nimmt auch Handles und antwortet unter der angefragten Kennung. Geprüft: Alle
  drei Apps legen neue Unterhaltungen, Nachrichtenanfragen und Gruppen zuerst an (`POST /api/chats`) und versiegeln
  danach mit den Empfängern des angelegten Chats (wie das Web); Schlüssel holen sie nur für Mitglieder
  (Sicherheitsnummer) und das Anruf-Gegenüber. iOS/iPadOS/macOS und Android lesen die Antwort jetzt ausdrücklich unter
  der angefragten Kennung (Kennungen URL-kodiert); Linux fragt den Endpunkt nicht ab. Bestehende Chats unverändert.
- **Gleichnamige unterscheidbar (iOS/iPadOS/macOS und Android, Linux schon in Runde 2):** Personensuche für Chats,
  „Person hinzufügen“, Mitgliederliste und Teilen zeigen unter dem Namen das Merkmal `sub` vom Server (öffentlicher
  Name bzw. Handle `~…`), nie den Anmeldenamen; ältere Server ohne Feld wie bisher.
- **Öffentlicher Name:** Der Server nimmt den eigenen Anmeldenamen nicht mehr an – die Apps zeigen seine Meldung am
  Feld. Ist ein früher gewählter Name der Anmeldename (`is_login`), steht unter dem Feld ein Hinweis, einen anderen zu
  wählen (alle drei Apps, de/en/es/ru/th).
- **Geprüft, ohne Änderung:** Zweiten Faktor entfernen (Bestätigung über `/api/account/security/confirm`) – keine App
  verwaltet TOTP/Passkeys selbst (nur Anzeige, Verwaltung im Web). Nextcloud-Blöcke: fremde Autoren kommen als Handle;
  die Apps vergleichen Block und Status über denselben Wert, reichen ihn als `?a=` weiter und erkennen eigene Blöcke
  am eigenen Namen – passt.
- Tests: `ios/Tests/Logic/ContractTests.swift`, `android/…/Contract24Test.kt`, `PublishTest.kt`,
  `linux/tests/test_contract24.py`.

#### iOS/iPadOS/macOS
- **Papierkorb: „Zurückholen“ löschte die Seite endgültig (iPhone/iPad, seit 1.0):** Zwei Knöpfe in einer Listenzeile
  ohne eigenen Stil lösten bei einem Tipp beide Aktionen aus. Jeder Knopf ist jetzt einzeln tippbar, „Endgültig
  löschen“ fragt vorher nach (mit Titel und Zahl der Unterseiten), die Zeilen sind zweizeilig und nennen die
  Elternseite. Dasselbe Muster an acht weiteren Stellen behoben (u. a. „Kopieren“/„In dieser App verwenden“ bei
  App-Schlüsseln, neuer Wiederherstellungsschlüssel „Übernehmen“/„Abbrechen“, Mein Backup, Nextcloud). Eine Prüfung in
  den Logik-Tests durchsucht alle Ansichten nach diesem Muster.
- **Datenbank: „Filter, Sortierung, Eigenschaften“ und Spalten-Einstellungen** öffnen auf iPhone/iPad als Blatt mit
  „Fertig“ (das Popover war 36 pt breit und leer); Filterzeilen sind auf dem iPhone zweizeilig.
- **Editor auf dem iPhone:** Die Schreibzeile wird über die Tastatur geholt, das „/“-Menü liegt angedockt über der
  Tastaturleiste. Schnelles Tippen beim Zeilenwechsel (Return in Liste/Checkliste/Absatz) verliert keine Zeichen mehr:
  Eingaben während des Fokuswechsels landen im neuen Feld.
- **„Umwandeln in“** gibt es nur noch für Textblöcke (Bild → Text löschte das Bild); geht beim Umwandeln etwas
  verloren (Unterpunkte, Inhalt eines Aufklapp-Blocks), fragt die App vorher.
- **Seitenverweise zeigen den aktuellen Titel** (wie im Web) – eine per „/Seite“ angelegte Unterseite blieb sonst
  „Unbenannt“. Nur aktualisierte Titel lösen kein Speichern aus.
- **Mein Backup → „Verwalten …“** öffnet die Verwaltung (schloss vorher die Einstellungen).
- **Gruppenanruf-Knöpfe** erscheinen gleich nach dem Entsperren der Chats, nicht erst nach einem Neustart.
- **Leiste „Anruf läuft auf …“** verdeckt die Navigationsleiste nicht mehr; der Gerätename darf zweizeilig sein.
- **Große Schrift:** Datenbank-Spalten wachsen mit (kein silbenweiser Umbruch, keine Überlappung), die Chatliste zeigt
  Zeit und Zähler unter dem Namen.
- **Trenner** als waagerechte Linie, **Zitat-Quelle** wird angezeigt, **Dienste** ohne rotes „Abgebrochen“ und mit
  Leerzustand, Seite nach „In den Papierkorb“ wird geschlossen, Anmeldung: Fehlermeldung direkt unter dem Feld und
  Sprachknopf bei offener Tastatur ausgeblendet, Nextcloud: ungültige Adresse wird als solche gemeldet, „Los“ auf der
  Tastatur verbindet.
- **Suche `name@server`:** Hinweis, dass dabei der öffentliche Name zählt (nicht der Anmeldename).
- **Entwickler-Builds** (Debug) erlauben http auch zu privaten Netzen (z. B. Testserver im LAN); Release unverändert
  nur https.
- Version der Apple-Apps auf 2.4.0; Swift-6-Warnung im Live-Kanal behoben.

#### iOS/iPadOS/macOS – zweite Runde
- **Editor verliert beim schnellen Tippen keine Zeichen mehr (Datenverlust, iPhone/iPad/Mac):** Nach einem Return
  gingen Zeichen und Zeilen verloren oder landeten im falschen Punkt („Mittel:⏎“ → „Mitte“ + leere Absätze,
  „Punkt B“ → „Punk“), und der Server speicherte den kaputten Stand. Ursachen: mehrere Tastendrücke in einer Änderung
  wurden am falschen Zeichen getrennt; das alte Feld setzte sich nach dem Weiterreichen zurück und verschluckte die
  nächste Eingabe; spät Weitergereichtes blieb liegen; eigene Änderungen wurden als Eingabe gedeutet. Jetzt rechnet
  jedes Feld gegen den zuletzt verbuchten Stand (`EditorFlow`), getrennt wird genau am Zeilenumbruch, und ein Feld,
  das den Fokus schon abgegeben hat, reicht nur noch Neues an das neue Feld weiter (auch Rückschritt). Return mitten
  im Text setzt den Cursor im neuen Block an den Anfang.
- **Doppeltes Return am Ende einer Liste bzw. „Typ → Text“:** Die Tastatur ging zu und weiter Getipptes war weg. Der
  leere Punkt wird erst entfernt, wenn der neue Absatz den Fokus hat; ein eben eingefügtes Feld holt sich den Fokus
  mehrmals, statt das Bearbeiten beim ersten Fehlschlag zu beenden.
- **„/“-Menü:** feste Höhe aus der Trefferzahl – ein einzelner Treffer („/Seite“) liegt nicht mehr halb unter der
  Tastaturleiste. **Return wählt den ersten Treffer** (auch am Mac).
- **„/“-Menü bei schnellem Tippen (Tipptest nach dem Zusammenführen):** Kamen „e⏎“ in einer Änderung an oder wurde
  „/Seite⏎“ direkt nach einem Return getippt (Weiterreichen ans neue Feld), entstand ein Absatz „/Seite“ statt der
  Unterseite. Gezählt wird jetzt die Zeile vor dem Return, auch bei weitergereichter Eingabe. „/Checkliste⏎eins“ in
  einem Zug verlor Zeichen („e“ statt „eins“), weil das Feld des Absatzes mit der Tastatur verschwand: Die Liste kommt
  jetzt hinter den Absatz, der erst geht, wenn der Listenpunkt den Fokus hat. Echter Tipptest im Simulator (XCUITest,
  200 Zeichen, mehrfaches Return, Checkliste mit Return-Folgen, „/Seite⏎“) speichert und zeigt den Text exakt.
- **Leiste „Anruf läuft auf …“:** „Hinzufügen“ und „Hierher übernehmen“ werden nie mehr silbenweise umbrochen; ist es
  zu eng (iPhone, große Schrift), stehen die Knöpfe unter dem Text.
- **Große Schrift:** Der Ansichtsname einer Datenbank steht in eigener Zeile statt nur „…“.
- **Datenbank:** Ein aktiver Filter ist am Regler-Symbol zu sehen (Akzentfarbe und Zahl, auch für VoiceOver).
- **Teilen:** Mit 1–2 Zeichen ohne exakten Treffer erscheint ein Hinweis auf 3 Zeichen statt „Niemand gefunden.“
- **Termin anlegen ohne Kalender:** Hinweis auf die eigene Kalender-Einstellung der App (nicht mehr „im Web“), Zeile
  „Kalender“ mit „Keiner verbunden“ und Knopf „Kalender verbinden …“.
- **Ganze Zeile antippbar:** „Papierkorb“ in der Seitenleiste und die Ziele in „Verschieben nach“.
- **Papierkorb:** „Endgültig löschen“ und „Papierkorb leeren“ fragen mit sichtbarem „Abbrechen“ nach. Hinweis
  „… in den Papierkorb verschoben“ zweizeilig und über der Suchleiste.
- **Mein Backup:** „Jetzt sichern“ und „Backups im Ziel anzeigen“ in eigenen Zeilen.
- **Chats:** Wiederherstellungsschlüssel-Feld gleich bereit zum Tippen; Chatliste auf dem iPad quer breiter, Unterzeile
  zweizeilig statt „Direkt-Chat · a…“.
- **VoiceOver:** Die Zeile „Sprache“ liest „Sprache, Deutsch“ mit Hinweis statt „Sprache, Deutsch, Sprache“.
- Tests: `ios/Tests/Logic/EditorFlowTests.swift` mit Nachbildung der Tippfolgen aus dem Testbericht (Verzögerung des
  Fokuswechsels 0–6 Tasten, 1–4 Tasten je Änderung).

#### Android
- **Video im Vollbild speichern:** Schließen, Dateiname und „Speichern“ lagen unter der Statusleiste und ließen sich
  nicht antippen – Videos konnten in der App gar nicht gespeichert werden. Kopfzeile und Bedienung halten jetzt Abstand
  zu Statusleiste, Kameraaussparung und Navigationsleiste. Gespeichert wird wie bisher ohne Berechtigung in die Galerie
  (Filme/Saga, Android 8/9: „Speichern unter“); „Gespeichert“ bzw. der Fehler erscheint jetzt auch im Vollbild.
- **Mitteilungen früh erlauben:** Beim ersten Öffnen der Chats nach der Anmeldung erklärt Saga einmal kurz, wofür
  Mitteilungen gebraucht werden (Nachrichten, Anrufe, Upload-Fortschritt), und fragt dann – nicht mehr erst beim ersten
  Anruf. Ohne Erlaubnis steht der Upload-Fortschritt weiter im Chat; nach einem Verbindungsabbruch heißt es dort
  „Wartet auf Verbindung …“ statt „Video wird vorbereitet …“.
- **Gelesen-Bestätigungen:** Bilder, Videos und Dateien zählen als gesehen, sobald ihre Zeile sichtbar war – auch wenn
  ihre Position erst danach ankommt; eine eigene Nachricht ohne Position zählt als gelesen, wenn die Bestätigung sie
  oder eine spätere Nachricht nennt (Bild blieb über 60 s bei ✓). Die „Gelesen“-Zeit älterer Nachrichten springt beim
  Öffnen und bei neuen Bestätigungen nicht mehr weiter: Es gilt die Zeit der ersten Bestätigung, die die Nachricht
  abdeckt (Zeit aus der signierten Bestätigung, nicht die Uhr des Geräts); die App merkt sich dafür nur Positionen und
  Zeiten und sendet beim erneuten Öffnen keine neue Bestätigung für schon Bestätigtes.
- **Version:** Die Apps tragen jetzt 2.4.0 (Vorabversionen „2.4.0-rc.N“ statt „2.3.1-rc.N“). Die Serverzeile zeigt,
  was der Server unter `/api/version` meldet.
- **Teilen über Servergrenzen:** `name@server` findet eine Person nur über ihren öffentlichen Namen. Ohne Treffer sucht
  die App zusätzlich im Adressbuch dieses Servers nach dem Namen und zeigt nur dessen Treffer (z. B. Nora, mit der
  schon ein Chat läuft).
- **QR-Anmeldung ohne Kamera:** verständliche Meldung statt Ausnahme-Text und der Knopf „Link einfügen“
  (Kopplungslink aus der Zwischenablage).
- **Anzeige und Bedienungshilfen:** „Benachrichtigungen“ in Seiten- und Navigationsleiste wird nicht mehr mitten im
  Wort umbrochen (Schrift passt sich an, notfalls „…“); das Anmeldefenster im Browser erscheint in der Sprache der App;
  „Neuer Chat“ hat eine Beschreibung für TalkBack.
- **Testbuild (Debug):** erlaubt http zu Testservern im privaten Netz (192.168.x.x, 10.x.x.x, 172.16–31.x.x, *.local,
  localhost/Emulator). Ein abgewiesener Kopplungslink wird nicht mehr still ignoriert, sondern mit Grund gemeldet.
  Release unverändert: nur https.
- **Versionsverlauf:** „Diese Version wiederherstellen“ fragt jetzt nach (Datum des Stands) und warnt ausdrücklich,
  wenn der gewählte Stand leer ist. Die Liste zeigt, was der Server liefert (dass nur der leere Anfangsstand erschien,
  behebt der Server).
- Tests: Lesezeit-Historie, Position aus der Reihenfolge, private Netze, Sprache im Anmeldelink, Adressbuch-Ausweichsuche,
  Mitteilungs-Abfrage, Kamera-Meldung.

#### Android – zweite Testrunde
- **Tabelle nach „+ Spalte“ (Datenverlust-Gefahr):** Die Zellfelder waren nur nach ihrer Position gemerkt. Nach dem
  Einfügen einer Spalte (oder Zeile) behielt das Feld an der alten Position seinen eigenen getippten Text und zeigte ihn
  weiter an – wer dort weiterschrieb, änderte eine andere Zelle als die angezeigte. Die Felder setzen jetzt neu auf,
  sobald sich der Aufbau der Tabelle ändert; die Anzeige entspricht immer dem Gespeicherten, die Schreibmarke bleibt in
  ihrer Zelle.
- **Erster Anruf auf einem frischen Gerät ging verloren:** Beim Annehmen kamen nacheinander die Abfragen für Mikrofon
  und Mitteilungen. Während eines Anrufs fragt Saga jetzt nie nach Mitteilungen (auch der Erklär-Dialog wartet bis nach
  dem Anruf); beim Annehmen nur nach dem Mikrofon (bei Video auch Kamera). Während der Abfrage klingelt es weiter, das
  Zeitlimit wartet (höchstens 60 s), angenommen wird erst nach der Antwort; war der Anruf inzwischen beendet, sagt die
  App das.
- **Zurück nach der Anmeldung** öffnete die alte Anmeldeseite im Browser-Tab („Die Seite war zu lange offen“). Nach der
  Rückkehr holt sich die App mit CLEAR_TOP nach vorn und schließt so den Anmelde-Tab.
- **Geteilte Seite beim Leser:** Tabellen mit leeren Zellen waren verschoben (leere Zellen flacher, Linien mitten durch
  Zellen); alle Zellen einer Zeile sind jetzt gleich hoch.
- **Videos:** Anhänge ohne echten Namen („1000000020.mp4“ aus der Foto-Auswahl) heißen jetzt nach Art, Datum und Chat,
  z. B. „VID_20261020_1130_Nora-Vogel.mp4“; echte Dateinamen bleiben. Langdruck auf ein Video bietet „Speichern“ und
  „Vollbild“, das Nachrichten-Menü „Video speichern“. Der Player zeigt keine „Zurück/Weiter“-Knöpfe mehr; ist die
  Fassung „optimiert 720p“ größer als das Original, wird das Original gesendet.
- **Anruf: „Kamera an“ ohne Kamera** meldet „Dieses Gerät hat keine Kamera.“; im Editor wird „Foto aufnehmen“ auf
  Geräten ohne Kamera nicht angeboten.
- **Bedienungshilfen:** Alle schwebenden Knöpfe („Neuer Termin“, „Lesezeichen hinzufügen“, „Neuer Chat“) tragen ihren
  Namen; Bilder im Editor ohne Unterschrift heißen „Bild“; Aufgaben-Haken nennen Text und Aktion („Erledigen“/„Wieder
  öffnen“); „⋯“ unter Tabellen heißt „Weitere Tabellen-Aktionen“.
- **Kleineres:** „Block gelöscht · Rückgängig“ wird nicht mehr nach ~3 s von der nächsten Meldung verdrängt (Meldungen
  ohne Aktion kommen danach); Fehlermeldung beim Prüfen der Server-Adresse nicht mehr doppelt („Server nicht
  erreichbar: Server nicht erreichbar“); Sortieren-Dialog zeigt Eigenschaft und Richtung untereinander in voller Breite.
- **Geprüft, ohne Änderung:** Die gespeicherte Ansicht „Offen“ zeigte alle Einträge, weil sie auf dem Teststand ohne
  Filter gespeichert ist (Demo-Daten; Filter- und Sortierdialog leer). Die App liest Filter und Sortierung gespeicherter
  Ansichten und schickt sie mit (`view`, `filters`, `sorts` an `/rows`). „Dienste“ sind Einstellungen des Servers;
  eigene Lesezeichen legt die App wie das Web an.
- Tests: `android/…/Tt24AndroidR2Test.kt` (Ursache und Behebung des Tabellenfehlers, Berechtigungen beim Annehmen,
  gespeicherte Filter, Dateinamen, Meldungen).

#### Linux
- **Fokus nach Tabelle bzw. Datenbank (Datenverlust):** Nach dem Einfügen sprang die Schreibmarke an den Seitenanfang,
  Getipptes landete in der ersten Überschrift. Jetzt steht sie in der ersten Zelle der Tabelle bzw. in einem (leeren)
  Absatz nach Datenbank, Aufgaben, Kalender, Schaltfläche und Bild; Tabellenzellen behalten den Fokus auch nach „Zeile“/
  „Spalte“. Was getippt wird, während der Server die Datenbank anlegt, bleibt erhalten.
- **„/“-Menü:** zeigt alle Blocktypen (bisher 12 von 26) und rollt mit den Pfeiltasten mit. Der Name zählt vor dem
  Stichwort wie im Web: „/tabelle“ legt eine Tabelle an, „/kalender“ den Kalender-Block (bisher jeweils eine
  Datenbank); „/überschrift 2“ mit Leerzeichen geht.
- **Gelesen ✓✓:** Neue Nachrichten im offenen, sichtbaren Chat werden nach dem Anordnen bestätigt (bisher erst beim
  Rollen oder Fensterwechsel); meldet die Chat-Liste den offenen Chat noch als ungelesen, wird er gleich wieder gelesen
  gemeldet (Zähler, Glocke). Nach dem Annehmen einer Anfrage wird der Online-Status abonniert.
- **Version wiederherstellen** nur nach Rückfrage („Der aktuelle Inhalt der Seite wird durch die Version vom … ersetzt“).
- **Block löschen** (Menü bzw. Entf auf einem ausgewählten Block) zeigt „Block gelöscht“ mit **Rückgängig**.
- **Seiten im Papierkorb:** Eine offene Seite, die (auch als Unterseite) in den Papierkorb ging, ist gesperrt und zeigt
  „Diese Seite liegt im Papierkorb …“ mit **Zurückholen**; „Zurück“ führt nie auf eine solche Seite. Meldet das Speichern
  404, sagt die App das deutlich, behält die Eingaben als Entwurf und speichert sie nach dem Zurückholen.
- **Seitenverweise** zeigen den aktuellen Titel (bisher blieb ein Verweis auf eine umbenannte Unterseite „Unbenannt“).
- **Dunkelmodus:** Eigene Symbole (Chats, Glocke, Kommentare, Teilen, Schloss …) liegen jetzt als Thema „hicolor“ vor
  und werden wie Systemsymbole eingefärbt (bisher dunkelgrau auf dunklem Grund).
- **Schmales Fenster (Telefon-Breite):** schmalere Ränder und Griffe, die Leiste unter Tabellen bricht um, die
  Datenbank-Leiste wird zweizeilig (Reiter oben, darunter Suche, ⚙, Neu) – nichts läuft mehr rechts aus dem Fenster.
- **Initialen** im Profilkreis nur aus Buchstaben des Namens („AB“ statt „A(“, „A1“); eigene Kommentare mit den
  Initialen des Kontos statt „D“ von „Du“.
- **Übersetzungen:** Dateigrößen in der Sprache der App („44 Bytes“), Reiter „Mitteilungen“ in Russisch/Spanisch/Thai
  übersetzt (bisher „Push“), Tastenkürzel-Übersicht mit „Strg“, „Umschalt“, „←“ wie in den Tooltips.
- **Kleineres:** Titel neuer Seiten bekommt zuverlässig den Fokus; Enter auf der leeren letzten Zeile bzw.
  Umschalt+Tab führt aus einem Toggle heraus; Schaltfläche „Neuer Datenbank-Eintrag“/„Seite öffnen“ ohne Ziel lässt sich
  nicht speichern, ein Klick ohne Ziel sagt es; Hinweis „n Filter“ in gefilterten Datenbank-Ansichten; Leerzustand bei
  „Dienste“; Kalender ohne Namen zeigen den letzten Teil der Adresse; Hinweis auf den Kalender nennt „Einstellungen →
  Konto → Kalender“; Personensuche mit 1–2 Zeichen erklärt „mindestens 3 Zeichen“; Adressfeld in den Einstellungen
  beim Öffnen nicht mehr markiert; Rückfragen beim Koppeln nennen den Port; geht kein Browser auf, wird die Adresse
  kopiert und angezeigt; Papierkorb-Zeilen werden umbrochen statt abgeschnitten; Videos spulen genau (nicht mehr an
  das letzte Schlüsselbild); „✓✓“ kräftiger; Hinweistext mittig zum Emoji.
- **Runde 2 – Absturz beim Blockmenü per Tastatur (Datenverlust):** Menütaste bzw. Umschalt+F10 → „Löschen“,
  „Duplizieren“ oder „Verschieben“ beendete die App (Speicherzugriffsfehler in GTK), die Änderung ging verloren. Das Menü
  hing am Textfeld des Blocks, das beim Neuaufbau verschwand. Menüs hängen jetzt nie an einem Textfeld (sie zeigen auf
  die Schreibmarke), und der gewählte Eintrag läuft erst, wenn das Menü zu und abgehängt ist – für alle Menüs der App,
  unabhängig von der GTK-Version. Löschen über die Tastatur zeigt wie über den Griff „Block gelöscht“ mit Rückgängig.
- **Runde 2 – Gelesen ✓✓ in Chats über Servergrenzen:** Eigene Nachrichten auf der anderen Instanz als dem Heim des
  Chats blieben dauerhaft bei ✓ – die schon geladene Kopie bekam ihre Position `fseq` nie. Sie kommt jetzt aus der
  Antwort beim Senden, dem Live-Ereignis der Zustellung und späteren Serverlisten; die Bestätigung wird wie bei Android
  über diese Reihenfolge zugeordnet.
- **Runde 2 – Gruppenanrufe klingeln:** Die App meldet dem Server ihre Fähigkeiten (`PUT /api/calls/caps`, nur `multi`:
  Einladung und Klingeln, das Gespräch läuft im Browser). Bisher galten reine Linux-Nutzer als „braucht Saga 2.4“ und
  wurden nicht eingeladen. Server ohne Gruppenanrufe bekommen nichts gemeldet.
- **Runde 2 – Gleichnamige Personen unterscheidbar:** Teilen (Suche und Zugriff-Liste), neue Unterhaltung, „Person
  hinzufügen“ und Mitgliederliste zeigen unter dem Namen das Merkmal vom Server (öffentlicher Name bzw. Handle `~…`),
  nie den Anmeldenamen.
- **Runde 2 – Datenbank-Eintrag im Peek:** Status, Datum usw., die in der Tabelle (auch hinter dem Peek) oder von einer
  anderen Person gesetzt werden, erscheinen sofort im offenen Eintrag statt „Leer“; Tabellen laden bei Änderungen an
  Zeilen durch andere neu.
- **Runde 2 – Tabellen:** Die Leiste unter einer Tabelle („Zeile“, „Spalte“, „Kopfzeile“, ⋮) lag über den folgenden
  Blöcken; sie steht jetzt breit in einer Zeile und bricht nur im schmalen Fenster um.
- **Runde 2 – Kleineres:** „Dienste“ ohne Einträge bzw. ohne Treffer zeigte wegen eines Programmfehlers nichts an (gleicher
  Fehler beim Kopieren im Assistenten und beim Test-Push behoben, mit Prüfung im Test); Titel neuer Seiten und
  Unterseiten bekommt den Fokus auch, wenn die Seite erst nach dem Klick aufgebaut wird; Mitgliederliste „du“ statt
  „dir“, Personen des eigenen Servers „Person auf diesem Server“ statt „auf localhost:8197“; 370 px: Bilder ohne großen
  Leerraum darüber, Geräte in Einstellungen → Chats mit Symbol-Knopf (Text bricht nicht mehr Wort für Wort um),
  Datenbank-Seite mit Rand rechts.
- Tests: `linux/tests/test_tt24.py`, `linux/tests/test_r2.py`, `linux/tests/blockmenu_keys.py` (echte Hauptschleife).

### Behoben – Chats über Servergrenzen
**Android – eigene Nachricht blieb auf „⏳ wird zugestellt“:** In einem Direkt-Chat, dessen Heim der andere Server ist,
zeigte die App eine längst zugestellte eigene Nachricht weiter als ausstehend (Server 2.3.0 melden die sofortige
Bestätigung nicht als Live-Ereignis). Die App übernimmt die Bestätigung jetzt aus der Antwort beim Senden und gleicht
wartende eigene Nachrichten beim Nachladen und alle 15 Sekunden mit dem Server ab – auch schon hängende heilen so von
selbst, „nicht zugestellt“ erscheint ebenfalls; eine vom Server verworfene Kopie verschwindet.

**iOS/iPadOS/macOS – eigene Nachricht blieb auf „⏳ wird zugestellt“:** Derselbe Fehler, dieselbe Abhilfe wie unter
Android: Die Bestätigung aus der Antwort beim Senden zählt als zugestellt, und solange eigene Nachrichten warten, gleicht
die App sie beim Nachladen und alle 15 Sekunden mit dem Server ab – nur bei sichtbarem Chat im Vordergrund. Hängende
Nachrichten heilen so auch mit Servern 2.3.0 von selbst; „nicht zugestellt“ wird übernommen, eine vom Server verworfene
Kopie verschwindet.

**Linux – eigene Nachricht blieb auf „⏳ wird zugestellt“:** Derselbe Fehler, dieselbe Abhilfe wie unter Android: Eine
Antwort beim Senden ohne „wartet“ gilt als zugestellt, auch für eine schon mit ⏳ geladene Kopie. Solange eigene
Nachrichten warten und der Chat offen ist, gleicht die App sie beim Nachladen und alle 15 Sekunden mit dem Server ab –
ohne wartende Nachricht geht keine zusätzliche Anfrage raus. Hängende Nachrichten heilen so auch mit Servern 2.3.0 von
selbst; „nicht zugestellt“ wird übernommen, eine vom Server verworfene Kopie verschwindet.

### Behoben – Anrufe
**iOS/iPadOS/macOS – Anrufe verkleinern, Mitteilungen während eines Anrufs:**
- **Zurück in die App während eines Anrufs (iPhone/iPad):** Der Anrufbildschirm hat oben links „Zurück zur App“
  (Pfeil nach unten). Der Anruf läuft weiter – Ton und Video bleiben verbunden –, Chats und Seiten sind bedienbar.
  Oben steht eine grüne Leiste „Anruf läuft – tippen zum Zurückkehren“ mit der Dauer; Tippen öffnet den Anruf wieder.
  Endet ein verkleinerter Anruf, erscheint nur ein kurzer Hinweis statt des Vollbilds. Bisher sah man nach dem Öffnen
  von Saga nur den Anrufbildschirm.
- **Hinweis im Chat:** In der Unterhaltung, zu der der laufende Anruf gehört, steht oben „Anruf läuft in diesem Chat“
  mit Dauer und „Zurück zum Anruf“.
- **Absturz beim Antippen einer Chat-Mitteilung während eines Anrufs behoben:** Bisher baute die App die Navigation
  (Bereich „Chats“ und Unterhaltung in einem Schritt) unter dem offenen Anruf-Vollbild um; die App stürzte ab, der
  Anruf brach mit ab. Jetzt wird der Anruf zuerst verkleinert, danach öffnet sich der Chat (Bereich und Unterhaltung
  nacheinander); der Anruf läuft weiter, die Leiste ist sichtbar. Dasselbe gilt für andere Mitteilungen und Links aus
  Widgets/Kurzbefehlen.
- **Mac:** Während eines Anrufs zeigt das Hauptfenster dieselbe Leiste („klicken zum Zurückkehren“ holt das Fenster
  „Anruf“ nach vorn) und den Hinweis im Chat.

**Android – Zurück in den laufenden Anruf:**
Lief ein Anruf und ging man in der App zurück in den Chat, zeigte nichts mehr, dass der Anruf noch aktiv ist – zurück
kam man nur über die Mitteilung.
- **Leiste „Anruf läuft · m:ss – tippen zum Zurückkehren“** oben in der App auf allen Bildschirmen außer dem
  Anrufbildschirm (beim Aufbau „verbindet“, beim Klingeln „Eingehender Anruf von …“). Tippen öffnet den laufenden
  Anruf wieder – ohne Neuaufbau, Ton und Bild laufen weiter.
- **Im betroffenen Chat** zusätzlich „Zum Anruf zurückkehren“; die Anruf-Knöpfe dort führen während des Anrufs
  ebenfalls zurück statt „Du telefonierst gerade schon“ zu melden.
- **Zurück (Taste/Geste) im Anrufbildschirm minimiert** nur (neu auch ein Knopf „Anruf minimieren“ oben links);
  aufgelegt wird ausschließlich mit „Auflegen“. Anrufbildschirm und Vordergrund-Dienst bleiben erhalten, erneutes
  Öffnen baut keine zweite Verbindung auf.

## [2.3.0] – 2026-10-19

Passt zu Saga-Server 2.3. **Die neuen Funktionen brauchen Saga-Server 2.3; ältere Server funktionieren weiter**
(dort blenden die Apps die neuen Bereiche aus und arbeiten wie bisher).

**Höhepunkte**
- **Föderation:** Chats, Anrufe, Gruppen, Seiten und Datenbanken über Servergrenzen – in allen Apps, Ende-zu-Ende
  verschlüsselt, mit Nachrichtenanfragen beim Erstkontakt.
- **Mein Backup:** das eigene Saga-Konto verschlüsselt in die eigene Nextcloud oder auf ein WebDAV-Ziel sichern,
  mit Zeitplan und selbst gewählten Ausnahmen.
- **Nextcloud-Dateien in Seiten:** Bilder, Dokumente und Ordner aus der eigenen Nextcloud einfügen, mit Vorschau.
- **Schneller:** Delta-Abgleich, virtuelle Listen und schnellerer Start auf allen Plattformen.

### Neu – Apps Teil 3 (Saga 2.3): Mein Backup, Nextcloud-Dateien, lesbare Backup-Meldungen
Alle drei Plattformen zeigen „Mein Backup“ und „Nextcloud“ nur bei Servern, die es können (ältere Server 2.1/2.2:
ausgeblendet), stellen den Block `nextcloud` dar und schreiben ihn unverändert zurück. Android ergänzt zusätzlich
„Mitglied entfernen“ in Gruppen.

#### iOS/iPadOS/macOS
- **Einstellungen → „Mein Backup“:** Status (letztes erfolgreiches Backup, nächster Lauf, laufender Schritt bzw. Fehler
  des letzten Laufs, letzte Läufe) und „Jetzt sichern“ direkt in den Einstellungen; „Verwalten …“ öffnet alles Weitere:
  Ziel verbinden (Nextcloud per Login Flow v2 – Link öffnet im Browser, die App fragt den Server ab – oder WebDAV mit
  Benutzer/Passwort), Verbindung prüfen, Trennen; Schlüsselpaar erzeugen (privater Schlüssel nur einmal angezeigt, zum
  Kopieren/Teilen bzw. am Mac als Datei an einen selbst gewählten Ort, nie gespeichert; Bestätigung mit den letzten 6
  Zeichen) oder eigenen öffentlichen Schlüssel eintragen, Schlüssel entfernen; Kategorien und ausgeschlossene
  Seitenbäume (nur, wenn der Server sie meldet); Zeitplan (aus/wöchentlich/täglich – täglich nur, wenn der Admin es
  erlaubt), Uhrzeit, Wochentag, Aufbewahrung; Backups im Ziel anzeigen und herunterladen; Einspielen eines Backups aus
  dem eigenen Ziel ins eigene Konto (privater Schlüssel nur für diesen Vorgang), Backup-Dateien weiter im Web.
- **Einstellungen → „Nextcloud“:** eigene Nextcloud verknüpfen (Login Flow v2), Status (verbunden als …, seit, zuletzt
  genutzt), Trennen mit Rückfrage.
- **Block „Nextcloud-Datei“:** Karte mit Symbol je Art, Name, Größe und Datum; Bilder mit Vorschau über den
  Saga-Proxy, Ordner mit den ersten Einträgen, „Herunterladen“ (Mac: Sichern-Dialog, iPhone/iPad: Teilen-Blatt) und „In
  Nextcloud öffnen“; nicht verfügbare Dateien als Karte ohne Inhalt. Der Block wird beim Speichern unverändert
  zurückgeschrieben (Freigaben ändert die einfügende Person im Web). Einfügen über „/“ → „Nextcloud-Datei“: Auswahl aus
  der eigenen Nextcloud (Zuletzt, Ordner mit „Diesen Ordner einfügen“, Suche), „Als Verweis einfügen“ oder „Als Kopie
  übernehmen“ (auf Seiten anderer Saga-Server nur als Kopie). Lehnt der Server einen neuen Nextcloud-Block ab (Datei
  einer anderen Person kopiert: 403, Nextcloud nicht verbunden: 409), zeigt die Seite die Meldung des Servers samt
  Hinweis, statt einen Konflikt oder Zugriffsverlust anzunehmen; der Entwurf bleibt erhalten.
- **Benachrichtigungen:** „Mein Backup fehlgeschlagen“ (`userbackup.failed`) und für Admins `backup.failed` erscheinen
  mit eigenem Symbol und Titel statt als Seite; Antippen öffnet „Mein Backup“ bzw. den Admin-Bereich im Browser.
  Mitteilungs-Kategorien „Admin“ und „Anrufe“ sowie „Verpasste Anrufe“ mit lesbarem Text statt Rohschlüssel.
- Ältere Server (2.1/2.2) blenden die neuen Abschnitte aus; lokale Funktionen bleiben unverändert. Texte de/en/es/ru/th.
  Geprüft mit Logik-Tests und Ende-zu-Ende gegen einen Server 2.3 mit nachgemachter Nextcloud/WebDAV
  (`tests/fakedav.py`; `ios/Tests/CloudE2E`).
- Prüfung: absolute Links aus Benachrichtigungen und Mitteilungen öffnet die App nur noch bei `backup.failed`
  (Admin-Bereich), wie Android und Linux; „Nextcloud-Datei“ im „/“-Menü erscheint nur bei Servern ab 2.3.

#### Android
- **Einstellungen → „Mein Backup“** (nur bei Servern, die es können): Status mit letztem erfolgreichem Backup, nächstem
  Lauf, Fehler des letzten Laufs und den letzten Läufen, „Jetzt sichern“ (Fortschritt wird nachgefragt), „Backups im
  Ziel anzeigen“. Ziel verbinden: Nextcloud per Login Flow v2 (Anmeldung im Browser, die App fragt über den Server nach)
  oder WebDAV mit Benutzer und Passwort, „Verbindung prüfen“ und „Trennen“. Verschlüsselung: eigenen öffentlichen
  Schlüssel eintragen oder ein Schlüsselpaar erzeugen lassen – der private Schlüssel erscheint nur einmal (Teilen oder
  als vertraulich markiert kopieren), wird nie gespeichert und mit den letzten 6 Zeichen bestätigt. „Was gesichert
  wird“ (Kategorien) und „Seiten nicht sichern“ (Seitenbäume) nur, wenn der Server sie liefert; Zeitplan (aus,
  wöchentlich mit Wochentag, täglich – „täglich“ gesperrt, wenn der Admin höchstens wöchentlich erlaubt), Uhrzeit und
  Aufbewahrung. Einspielen: Hinweis und Knopf „Im Browser öffnen“.
- **Einstellungen → „Nextcloud“:** eigenes Konto verknüpfen (Login Flow v2) bzw. trennen, mit „Verknüpft seit“ und
  „Zuletzt genutzt“.
- **Nextcloud-Dateien in Seiten:** Der Block `nextcloud` erscheint als Karte mit Typ-Symbol, Name, Größe und Datum,
  Bilder und Dateien mit Vorschau über den Saga-Proxy, Ordner mit ihren ersten Einträgen, „Herunterladen“ (über Saga,
  dann Öffnen/Teilen) und „In Nextcloud öffnen“ (nicht auf Seiten anderer Server); ohne Inhalt eine verständliche
  Karte. Der Block wird unverändert zurückgespeichert. Einfügen über „+“ → „Nextcloud-Datei …“ (Zuletzt, Ordner,
  Suche) aus der eigenen verknüpften Nextcloud. Lehnt der Server eine neu eingefügte Datei ab (z. B. aus der Nextcloud
  einer anderen Person), meldet der Editor das verständlich statt eines Konflikts oder „Zugriff verloren“; „Als Kopie
  speichern“ lässt Dateien anderer Personen mit Hinweis weg.
- **Benachrichtigungen:** `userbackup.failed` und `backup.failed` erscheinen lesbar als Systemmeldung; Antippen öffnet
  „Mein Backup“ bzw. den Admin-Bereich im Browser. Mitteilungen: Kategorie „Admin: fehlgeschlagene Server-Backups“,
  nur wenn der Server sie für das Konto anbietet.
- **Gruppen:** Admins freier Gruppen können Mitglieder entfernen (mit Rückfrage), auch in Gruppen über Servergrenzen –
  wie Web, iOS/macOS und Linux.
- Ältere Server (2.1/2.2) und lokale Funktionen bleiben unverändert. Texte de/en/es/ru/th. Geprüft mit Unit-Tests
  (`Apps23cTest`) und Ende-zu-Ende im Emulator gegen einen Server aus 9009d43 mit nachgemachter Nextcloud
  (`tests/fakedav.py`).

#### Linux
- **Einstellungen → „Mein Backup“** (Server ab 2.3, sonst unsichtbar): Status (letztes erfolgreiches Backup, nächster
  Lauf, laufendes Backup mit Schritt, Fehler des letzten Laufs, letzte Läufe), „Jetzt sichern“, Backups im Ziel
  (verschlüsselt herunterladen), Ziel verbinden – Nextcloud per Login Flow v2 (Link öffnet im Browser, die App fragt den
  Server ab) oder WebDAV mit Benutzer/Passwort –, „Verbindung prüfen“ und „Trennen“. Eigenen öffentlichen Schlüssel
  eintragen oder ein Schlüsselpaar erzeugen lassen: der private Schlüssel erscheint nur einmal im Dialog (kopieren oder
  als Datei sichern), wird mit den letzten 6 Zeichen bestätigt und nie gespeichert; Schließen ohne Bestätigung verwirft
  den Vorgang. Inhalt (Kategorien) und – wenn der Server sie liefert – ausgeschlossene Seitenbäume, Zeitplan (aus,
  wöchentlich mit Wochentag, täglich, wenn der Server es erlaubt), Uhrzeit und Anzahl der aufbewahrten Backups.
  Einspielen: Hinweis und Knopf „Im Browser öffnen“.
- **Einstellungen → Konto → „Nextcloud“:** eigenes Nextcloud-Konto per Login Flow v2 verknüpfen bzw. trennen (Server ab
  2.3, sonst unsichtbar).
- **Nextcloud-Dateien in Seiten:** Der Block `nextcloud` erscheint als Karte mit Typ-Symbol, Name, Größe und Datum,
  Bildvorschau bzw. ersten Ordnereinträgen über den Saga-Proxy, „Herunterladen“ und „In Nextcloud öffnen“; ohne Inhalt
  (getrennt, kein Zugriff, gelöscht) ein Hinweis. Die Person, die den Block eingefügt hat, kann „Auf veröffentlichter
  Seite zeigen“, „Über verbundene Server zeigen“ und „Als Kopie übernehmen“; Blöcke bleiben beim Speichern unverändert.
  Neu im „/“-Menü: „Nextcloud-Datei“ – Auswahl aus der eigenen Nextcloud (Zuletzt, Suche, Ordner, „Diesen Ordner
  einfügen“) als Verweis oder als Kopie (Seiten anderer Saga-Server: nur als Kopie). Nextcloud-Blöcke anderer Personen
  lassen sich nicht in andere Seiten einfügen (Hinweis); lehnt der Server das Speichern deswegen ab (403/400/409), sagt
  die App das verständlich, statt die Seite als „nur noch lesen“ zu behandeln.
- **Benachrichtigungen und Mitteilungen:** „Mein Backup fehlgeschlagen“ (`userbackup.failed`, Klick öffnet „Mein
  Backup“) und „Backup fehlgeschlagen“ für Admins (`backup.failed`, öffnet den Admin-Bereich im Browser) erscheinen
  lesbar mit eigenem Symbol; die Mitteilungs-Kategorie „Admin: Backup fehlgeschlagen“ zeigt die App nur, wenn der
  Server sie anbietet. Texte in Deutsch, Englisch, Spanisch, Russisch und Thai. Ältere Server (2.1/2.2) und lokale
  Funktionen bleiben unverändert. Geprüft mit `tests/test_23c.py` und Ende-zu-Ende gegen einen Server mit
  nachgemachtem Nextcloud/WebDAV-Ziel (`tests/real23c.py`).

### Neu (Linux)
- **Chats über Servergrenzen (Saga 2.3, Föderation E1–E3):** Die Linux-App versteht jetzt das Chat-Format
  `saga-chat/v2` und meldet das dem Server (`X-Saga-Chat: 2`) – Chats mit Personen verbundener Saga-Server erscheinen
  damit vollwertig statt nur als Hinweis. Personensuche in „Neue Unterhaltung“, „Person hinzufügen“ und im
  Teilen-Dialog sucht bei Servern ab 2.3 schon ab 1 Zeichen (bei 1–2 Zeichen nur genaue Treffer, auch `name@host`) und
  zeigt Personen anderer Server als „Name · host“ mit Profilbild. Ein Direkt-Chat beginnt als Nachrichtenanfrage: eigener
  Bereich oben in der Chat-Liste, statt des Eingabefelds „Annehmen“, „Ablehnen“ und „Sperren …“ (Person oder ganzer
  Server; bis zur Annahme keine Benachrichtigungen und kein Klingeln), Sperrliste mit „Entsperren“ und der Schalter „In
  Adressbüchern verbundener Server erscheinen“ unter Einstellungen → Chats. Nachrichten und Anhänge (mit
  Vorschaubild) werden mit `saga-chat/v2` verschlüsselt und signiert; Schlüssel der anderen holt die App über den
  eigenen Server und prüft Zertifikate und signierte Geräte-Liste selbst. Zertifikate v2 für die eigenen Geräte lädt
  sie still hoch (auch nach `chat.keys.changed`). Vertrauen beim ersten Kontakt je Handle (TOFU): Warnung bei
  Schlüsselwechsel (Senden und Anrufen erst nach „Verstanden“ oder Prüfen), Blockade, wenn die Person als „überprüft“
  markiert war, Ablehnung ungültiger Schlüssel oder einer zurückgedrehten Geräte-Liste; Sicherheitsnummer v2 mit
  Herkunft. Ist der andere Server gerade nicht erreichbar, zeigt die Nachricht „wird zugestellt“ (⏳), abgewiesene
  Nachrichten „nicht zugestellt“ mit „Erneut senden“; Systemzeilen (z. B. KI ein-/ausgeschaltet) erscheinen mittig.
  Anrufe gehen nur aus angenommenen Chats (Anfragen klingeln nie), das Klingeln in der App funktioniert auch für
  Anrufe von anderen Servern. Lokale Chats (v1), lokale Anrufe und ältere Server (2.1/2.2) bleiben unverändert.
  Geprüft mit allen Testvektoren `chat_v2.json` (Unit-Test) und Ende-zu-Ende gegen zwei verbundene Server
  (`tests/realfed.py`, Gegenprobe mit der Server-Referenz). Der Hinweis bei `name@server` ohne Treffer sagt jetzt,
  dass Personen anderer Server über ihren Anzeigenamen gefunden werden (statt „gibt es noch nicht“).

### Neu (Linux) – Seiten und Gruppen über Servergrenzen (Saga 2.3, Föderation E4–E6)
- **Seiten anderer Server vollständig:** Die App wertet `remote.caps` aus und zeigt auf fremden Seiten genau das, was
  der Server der Seite kann – Datenbanken öffnen und bearbeiten (Zeilen, Werte, Relationen, Spalten, neue Einträge),
  Unterseiten anlegen und innerhalb des geteilten Bereichs verschieben, Bilder und Dateien hochladen (die Datei liegt
  beim Eigentümer), Symbol, Titelbild, Schlagwörter und volle Breite, Versionen ansehen und wiederherstellen (ab
  „Bearbeiten“), Export als Markdown bzw. ZIP, Anwesenheit und Live-Aktualisierung (Abo beim Server der Seite) und der
  Seiten-Chat. Löschen, Teilen, Veröffentlichen, Duplizieren, Immich und KI bleiben wie bisher beim Eigentümer bzw. dem
  eigenen Server. Gegenstellen 2.1/2.2 (ohne `caps`) bleiben unverändert bei Lesen, Kommentieren und Titel/Inhalt.
- **Bearbeiten auf Servern ab 2.3:** Versionsverlauf und „Verschieben nach …“ (nur im geteilten Bereich mit denselben
  Freigaben, nie auf die oberste Ebene) auch mit der Rolle „Bearbeiten“.
- **Gruppen mit Personen anderer Server:** „Gruppe mit mehreren Personen“ nimmt Treffer anderer Server auf (Heim ist
  der eigene Server), Admins fügen Personen per Handle hinzu und entfernen sie; der Gruppenname kommt als
  verschlüsselte v2-Nachricht und wird mit den selbst geprüften Schlüsseln der absendenden Person entschlüsselt.
  Einladungen erscheinen als Nachrichtenanfrage („… hat dich in diese Gruppe eingeladen“), Systemzeilen zeigen
  Mitgliederwechsel mit Herkunft (hinzugefügt, entfernt, verlassen, Verbindung getrennt, Konto gelöscht) und „ab jetzt
  mit Personen anderer Saga-Server“. Kopfzeile, Chat-Liste und Mitglieder zeigen, auf welchem Server der Chat liegt.
  Umgestellte Seiten-Chats lesen ältere Nachrichten (ohne `sender_handle`) weiter mit v1; Schlüssel von Personen
  dritter Server (über das Heim) werden wie immer selbst geprüft. Der Hinweis „Gruppen mit Personen anderer
  Saga-Server kommen mit einem späteren Update“ entfällt.
- Prüfung: Schlüssel großer Gruppen (mehr als 20 Personen) werden in Teilen geholt (vorher scheiterte das Senden),
  Schlüssel-Einträge mit doppelten Geräte-IDs werden verworfen, Systemzeilen nennen den Server aus dem Handle, und auf
  gesperrten Seiten bietet nur der Eigentümer „Diese Version wiederherstellen“ an.
- Geprüft mit `tests/test_fed23b.py` (nachgebauter Server) und Ende-zu-Ende gegen drei verbundene Server
  (`tests/realfed23b.py` Seiten/Datenbanken, `tests/realfed23b_chat.py` Gruppen und Seiten-Chats).

### Neu (Android) – Chats und Anrufe über Servergrenzen (Saga 2.3, Föderation)
- **Direkt-Chats mit Personen verbundener Saga-Server:** „Neue Unterhaltung“ findet Personen anderer Server über
  ihren Anzeigenamen (Adressbuch, Anzeige „Name · Server“ mit Profilbild) bzw. `name@server`; die erste Nachricht
  kommt beim Gegenüber als Nachrichtenanfrage an. Verschlüsselung im neuen Format `saga-chat/v2` (gebunden an den
  föderierten Handle und die globale Chat-Kennung, Anhänge und Vorschaubilder inklusive); die App prüft Zertifikate,
  die signierte Geräte-Liste und die Signaturen selbst. Alle Testvektoren (`tests/vectors/chat_v2.json`) laufen als
  Unit-Test (JVM) und auf dem Gerät. Die App meldet sich dafür mit `X-Saga-Chat: 2`.
- **Nachrichtenanfragen:** eigener Bereich oben in der Chat-Liste; in der Unterhaltung „Annehmen“, „Ablehnen“ und
  „Sperren …“ (Person oder ganzer Server) statt des Eingabefelds – bis zur Annahme keine Anrufe. Sperrliste mit
  „Entsperren“ über „Gesperrt“ in der Chat-Liste.
- **Adressbuch-Schalter:** Einstellungen → Konto → „Verbundene Saga-Server“ mit „In Adressbüchern verbundener Server
  erscheinen“ (wie Web und Linux; nur sichtbar, wenn der eigene Server mit anderen verbunden ist).
- **Vertrauen (TOFU) je Person eines anderen Servers:** Hinweis bei geändertem Schlüssel mit „Verstanden“, Sperre
  nach „überprüft“ bis zum erneuten Vergleich, Sicherheitsnummer v2, „✓ überprüft“ in der Kopfzeile; Senden und
  Anrufen sind bei Warnung/Sperre blockiert. Live-Ereignisse `chat.keys.changed` und `chat.request` werden ausgewertet.
- **Zustellstand:** „wird zugestellt“, solange der andere Server nicht erreichbar ist, „nicht zugestellt“ mit
  „Erneut senden“; Systemzeilen (z. B. KI ein-/ausgeschaltet); schreibgeschützte Chats zeigen den Grund.
- **Anrufe aus angenommenen Chats über Servergrenzen** (`saga-call/v2`, Handles statt Benutzernamen).
- **Suche ab 1 Zeichen** in Chat und Teilen-Dialog (1–2 Zeichen: nur genaue Namen, z. B. kurze Namen wie „hd“);
  Treffer anderer Server im Teilen-Dialog mit „Name · Server“ und Profilbild.
- Lokale Chats (`saga-chat/v1`), lokale Anrufe und Server 2.1/2.2 bleiben unverändert nutzbar.

### Neu (Android) – Seiten und Gruppen über Servergrenzen (Saga 2.3, Föderation E4–E6)
- **Seiten anderer Saga-Server je nach Fähigkeit ihres Servers** (`remote.caps`): Unterseiten anlegen (Seitenleiste,
  Rolle Bearbeiten), Bilder hochladen (die Datei liegt beim Server der Seite), Datenbanken öffnen samt Zeilen (vom
  Server der Seite gerechnet, auch eingebettete Datenbanken), Versionsverlauf ansehen und wiederherstellen, Export,
  Anwesenheit und Live-Änderungen, Seiten-Chat. Ältere Gegenstellen (2.1/2.2) bleiben bei Lesen, Kommentieren und
  Titel/Inhalt bearbeiten.
- **Versionsverlauf und Export auch für eigene Seiten:** „Versionsverlauf“ (Eigentümer; mit Bearbeiten ab Server 2.3)
  mit Vorschau und „Diese Version wiederherstellen“; „Als Markdown exportieren“ bzw. „Mit Unterseiten exportieren
  (.zip)“ über den Speichern-Dialog des Systems.
- **Gruppen mit Personen anderer Server:** „Eigene Gruppe“ nimmt Personen verbundener Server auf (bei ihnen als
  Nachrichtenanfrage), „Person hinzufügen“ in Gruppen über Servergrenzen; Einladungen anderer Server erscheinen als
  Anfrage mit „{Name} ({Server}) hat dich in diese Gruppe eingeladen“. Gruppenname als v2-Nachricht (wird beim
  Hinzufügen erneut gesendet), Systemzeilen zu Mitgliedern mit Herkunft (hinzugefügt, verlassen, entfernt, getrennt,
  Konto gelöscht) und „ab jetzt mit Personen anderer Saga-Server“. Chat-Liste zeigt Art, Personenzahl und Heim.
  Personen dritter Server (Schlüssel über das Heim) werden wie alle selbst geprüft.
- **Umgestellte Seiten-Chats:** Nachrichten und Anhänge aus der Zeit vor der Umstellung bleiben lesbar (v1), neue
  Nachrichten gehen in v2; ein offener Chat lädt nach der Umstellung neu.
- Der Hinweis „Gruppen mit Personen anderer Saga-Server kommen mit einem späteren Update“ ist entfallen.
- Prüfung: Schlüssel-Einträge mit ungültigem Handle oder doppelten Geräte-IDs werden verworfen (wie iOS/Linux),
  Systemzeilen nennen den Server aus dem Handle, „Diese Version wiederherstellen“ auf gesperrten Seiten nur für den
  Eigentümer; zwei Lint-Fehler (`StateFlow.value` in der Oberfläche) behoben.
- **Kurzsuche nur bei Servern ab 2.3:** Personensuche in Chat und Teilen-Dialog ab 1 Zeichen nur, wenn der Server
  2.3 oder neuer ist; ältere Server wie bisher ab 3 Zeichen mit Hinweis „Mindestens 3 Zeichen“.
- Lokale Seiten und Chats sowie ältere Server bleiben unverändert.

### Behoben (Android)
- **Absturz, wenn ein Anruf gleich nach dem Annehmen scheiterte** (z. B. ungültiges Angebot): Der Anruf-Dienst wurde
  beendet, bevor er in den Vordergrund kam – Android 14+ beendete dann die App
  (`ForegroundServiceDidNotStartInTimeException`). Jetzt beendet sich der Dienst in diesem Fall selbst.

### Neu (iOS/iPadOS/macOS) – Seiten, Datenbanken und Gruppen über Servergrenzen (Föderation 2.3, E4–E6)
- **Seiten anderer Server vollständig:** Die App wertet `remote.caps` aus und bietet auf fremden Seiten genau das an,
  was der Server der Seite kann: Datenbanken öffnen und bearbeiten (Zeilen, Werte, Spalten, Ansichten; Relationen nur
  auf Datenbanken desselben Servers), Unterseiten und Zeilen anlegen, innerhalb des geteilten Bereichs verschieben,
  Bilder und Dateien hochladen (die Datei liegt beim Server der Seite), Symbol, Titelbild, Schlagwörter und volle
  Breite, Versionsverlauf ansehen und wiederherstellen (ab Rolle Bearbeiten), Export (Markdown/ZIP, macOS),
  Anwesenheit und Live-Aktualisierung sowie der Seiten-Chat. Server 2.1/2.2 bleiben bei Lesen, Kommentieren und
  Titel/Inhalt; Hochladen dorthin meldet verständlich, dass der Server es noch nicht kann.
- **Auch lokal ab Server 2.3:** Versionen und Verschieben (im geteilten Bereich) mit Rolle Bearbeiten; Fehler beim
  Wiederherstellen einer Version werden angezeigt statt verschluckt.
- **Gruppen mit Personen anderer Server:** „Gruppe mit mehreren Personen“ nimmt Treffer anderer Server auf (`handles`);
  der Gruppenname geht als verschlüsselte v2-Nachricht (`kind: title`) und wird nur nach eigener Prüfung des
  Absenders angezeigt. Eingeladene sehen „… (Server) hat dich in diese Gruppe eingeladen“ mit Annehmen/Ablehnen/Sperren.
  Admins fügen Personen anderer Server per Handle hinzu und entfernen Mitglieder; danach geht der Gruppenname erneut
  an alle (Neue sehen nur Nachrichten ab dem Beitritt). Systemzeilen zeigen Hinzufügen, Entfernen, Verlassen,
  Trennen der Server und „ab jetzt über Servergrenzen“ mit Herkunft; im Chat-Kopf stehen die Server der anderen.
- **Umgestellte Seiten-Chats:** Nachrichten aus der Zeit vor der Umstellung (ohne `sender_handle`) werden weiter mit
  v1 entschlüsselt und geprüft, neue gehen immer als v2. Schlüssel großer Gruppen holt die App in Teilen zu je 20.
- **Kurzsuche:** Personensuche ab 1 Zeichen nur noch bei Servern ab 2.3, bei älteren wie bisher ab 3 Zeichen mit Hinweis.
- **Schlüsselprüfung:** `checkKeysV2` verwirft zusätzlich ungültige Handles und Einträge mit doppelten Geräte-IDs
  (wie Linux/Android). Lokale Chats, lokale Seiten und ältere Server bleiben unverändert.
- Prüfung: Systemzeilen nennen den Server aus dem Handle, „Diese Version wiederherstellen“ auf gesperrten Seiten nur
  für den Eigentümer, russische Mehrzahl für „%lld Server“ ergänzt.
- Geprüft mit Logik-Tests (`ios/Tests/Logic`), den Testvektoren (`ios/Tests/ChatVectors`) und Ende-zu-Ende gegen
  drei verbundene Server (`ios/Tests/FedE2E`, `FED_PART=2`).

### Neu (iOS/iPadOS/macOS) – Chats und Anrufe über Servergrenzen (Föderation 2.3)
- **Personen anderer Saga-Server finden:** „Neue Unterhaltung“ zeigt Treffer aus dem Adressbuch verbundener Server
  mit Profilbild als „Name · Server“ (gleiche Namen bleiben unterscheidbar); `name@server` findet genau diese Person.
  Gesucht wird ab dem ersten Zeichen (der Server liefert bei 1–2 Zeichen nur genaue Treffer) – auch im Teilen-Dialog,
  der Personen anderer Server jetzt ebenfalls mit Herkunft zeigt.
- **Direkt-Chats über Servergrenzen** mit dem Krypto-Format `saga-chat/v2` (an den pseudonymen föderierten Handle und
  die globale Chat-Kennung gebunden): Die App lädt still ihre Zertifikate v2 und die signierte Geräte-Liste hoch, holt
  die Schlüssel der anderen Person über den eigenen Server und prüft sie selbst (Handle-Zertifikat, Geräte, signierte
  Geräte-Liste), verschlüsselt je aktivem Gerät plus Backup-Schlüssel, Anhänge und Vorschaubilder ebenfalls in v2.
  Zustellstatus („wird zugestellt“ bei nicht erreichbarem Server, „nicht zugestellt“ mit „Erneut senden“),
  Systemzeilen (z. B. KI ein/aus), KI-Antworten mit mitsigniertem Hash.
- **Nachrichtenanfragen:** Erstkontakt erscheint oben unter „Nachrichtenanfragen“ – lesbar, aber ohne Benachrichtigung
  und ohne Klingeln; „Annehmen“, „Ablehnen“ oder „Sperren …“ (Person oder ganzer Server). Gesperrte Personen und
  Server stehen unter Einstellungen → „Chats & Geräte“ und lassen sich dort entsperren. Schreibgeschützte Chats
  (Verbindung getrennt, Konto gelöscht) zeigen den Grund statt des Eingabefelds.
- **Vertrauen (TOFU):** Kopf mit „Name ist auf Server“ und „✓ überprüft“; Sicherheitsnummer v2 (mit QR-Code) und
  „Als überprüft markieren“. Hat sich der Schlüssel geändert, warnt der Chat bis „Verstanden“; war die Person
  überprüft, ist Senden bis zum erneuten Vergleich gesperrt; ungültige Zertifikate oder eine ältere Geräte-Liste
  werden abgelehnt. Live-Ereignisse `chat.keys.changed` und `chat.request` werden ausgewertet.
- **Anrufe** (`saga-call/v2`) aus angenommenen Direkt-Chats über Servergrenzen, in beide Richtungen; Anfragen klingeln
  nie.
- Die App meldet sich mit `X-Saga-Chat: 2`. Lokale Chats (v1) und Anrufe bleiben unverändert; ältere Server (2.1/2.2)
  sind weiter voll nutzbar (keine Föderations-Funktionen, sonst alles wie bisher).
- Tests: alle gemeinsamen Testvektoren `chat_v2.json` (Kopie in `ios/Tests/vectors`, Prüfung in `ios/Tests/ChatVectors`,
  TOFU-Regeln zusätzlich in den Logik-Tests) und ein E2E-Test `ios/Tests/FedE2E` gegen zwei verbundene Server mit der
  Referenz-App als Gegenseite.

### Geändert (alle Apps)
- **Testversionen als Release Candidate erkennbar:** Alles, was nicht das offizielle Release ist (Vorabversion von
  `testing`, Ad-hoc-Builds fürs MDM, lokale Builds), zeigt in Einstellungen/„Über“ jetzt `2.2.0-rc.N` statt nur
  `2.2.0` (N = Commits seit dem letzten Release) – nur das Release selbst zeigt `2.2.0`. Die Vorabversion auf GitHub
  heißt entsprechend `v2.2.0-rc.N` („Release Candidate“) statt `v2.2.0-testing`. Technisch bleiben App-Store-Version
  (iOS/macOS), versionCode (Android) und RPM-Version numerisch; das RPM einer Vorabversion heißt
  `saga-2.2.0-0.rcN` und wird vom Release `2.2.0-1` sauber ersetzt, Flatpak-Vorabversionen tragen einen
  „development“-Eintrag in den Metadaten. Der lokale Mac-Build bekommt eine echte Build-Nummer (Datum/Uhrzeit)
  statt „1“. Mac: „Über Saga“ im App-Menü zeigt dieselbe Version.
  Steht `VERSION` noch auf der gerade veröffentlichten Version (z. B. 2.1.0), zählt eine Testversion wie beim
  Server zur nächsten Patch-Version (`2.1.1-rc.N`, RPM `saga-2.1.1-0.rcN`) – Testversionen sind so immer erkennbar
  neuer als das Release.

### Behoben (alle Apps)
- **Hinweis statt „Keine Treffer“ bei name@server oder E-Mail:** Wer im Chat („Neue Unterhaltung“, auch Gruppe mit
  mehreren Personen, und „Person hinzufügen“) `name@server`, `@name@server` oder eine E-Mail-Adresse eingibt, sieht
  jetzt wie im Web, dass es Chats mit Personen anderer Saga-Server noch nicht gibt, Seiten aber per `name@server`
  (öffentlicher Name) teilbar sind und Personen hier über Name oder Benutzername gefunden werden – mit Link
  „Anleitung: Föderation“ (de/es eigene Anleitung, sonst englisch). Lokale Treffer haben Vorrang. Im Teilen-Dialog
  zeigen die Apps statt „Niemand gefunden.“ den Grund vom Server (`remote_hint` aus `GET /api/share/targets`, z. B.
  „nicht verbunden“ oder „öffentlicher Name statt E-Mail“); ältere Server ohne das Feld wie bisher.

### Behoben (iOS/iPadOS/macOS)
- **Kontowechsel nach abgelaufener Sitzung zeigt keine fremden Seiten mehr:** Lief die Sitzung ab (ohne Abmelden) und
  wurde danach ein *anderes* Konto angemeldet oder per QR-Code gekoppelt, waren die Seiten des alten Kontos kurz zu
  sehen, bis der neue Seitenbaum da war. Jetzt werden Liste, „Mit mir geteilt“, Heute und zuletzt geöffnete Seiten
  sofort ausgeblendet; gehört die neue Anmeldung zu einem anderen (oder nicht feststellbaren) Konto, werden
  Zwischenspeicher, Abgleich-Stand, Systemsuche (Spotlight), Web-Daten (außer der neuen Sitzung) und der
  Widget-/Teilen-Schlüssel des alten Kontos verworfen, bevor etwas Neues erscheint; eine offene Seite des alten Kontos
  lädt neu. Dasselbe Konto wieder angemeldet: nichts wird verworfen, die Liste ist sofort wieder da und es wird nur
  das Geänderte abgeglichen statt des ganzen Baums. Nach jeder Neuanmeldung gibt es außerdem einen frischen
  Widget-Schlüssel (der alte ging mit der alten Geräte-Anmeldung verloren); eine noch gültige alte Geräte-Anmeldung
  dieses Geräts (z. B. Schlüsselbund nicht lesbar) wird dabei samt Schlüssel abgemeldet – Geräte und Schlüssel
  sammeln sich nicht mehr an (bisher war nach ~10 Neuanmeldungen kein Schlüssel mehr frei); ein von Hand angelegter
  Schlüssel bleibt in Gebrauch. Lässt sich das Konto nicht feststellen (Server kurz nicht erreichbar), wird die
  Liste zwar ausgeblendet, eine offene Seite sendet ungesicherten Text aber weiter; kann er keinem Konto zugeordnet
  werden, erscheint er im Kopier-Dialog statt verworfen zu werden.
- **Seitenbaum beim Anmelden/Koppeln nur noch einmal geladen:** Ein noch laufender Abgleich wurde nach der
  Neuanmeldung mit dem alten Stand wiederholt und verworfen, danach kam der ganze Baum noch einmal (bei großen Konten
  zweimal die volle Liste). Laufende Abgleiche werden jetzt beim Anmelden abgebrochen und nicht wiederholt; während
  die Anmeldung übernommen wird, startet keiner – danach genau ein Abruf.

### Schneller (iOS/iPadOS/macOS)
- **Keine Hänger mehr beim Abgleich großer Konten:** Die Seitenliste wird jetzt im Hintergrund gelesen, verglichen
  und für Baum und Suche aufbereitet; die Oberfläche übernimmt nur noch das fertige Ergebnis. Bei 25.000 Notizen
  blockierte jeder Abgleich den Main-Thread bisher ~0,1 s (unverändert) bzw. ~0,2 s (mit Änderung), jetzt praktisch
  gar nicht. Seiten nachschlagen und Unterseiten im Baum gehen über einen Index statt jedes Mal alle Notizen zu
  durchsuchen.
- **Spotlight im Hintergrund und nur mit Änderungen:** Die Systemsuche wird nicht mehr nach jeder Änderung komplett
  gelöscht und neu aufgebaut, sondern bekommt nur geänderte, neue und gelöschte Einträge – gebündelt und nie auf dem
  Main-Thread. Gefunden wird dasselbe wie bisher (Seiten, Datenbanken und Datenbank-Einträge; Einträge werden nach
  den Seiten indiziert).
- **Weniger Datenverkehr:** Neue Seiten, Unterseiten, Datenbank-Einträge („Neu“, Schaltflächen, Widget-Link) und
  umbenannte Einträge erscheinen sofort lokal in der Liste, statt dass die App die komplette Seitenliste neu lädt.
  Gleichzeitige Abgleiche (Aktion, Minutentakt, mehrere Fenster) werden zusammengefasst. Meldet der Server
  Änderungen am Seitenbaum live (`notes.tree`), lädt die App die Liste sofort (kurz entprellt) nach und der
  Minutentakt lädt sie nur noch alle 5 Minuten als Sicherheitsnetz; bei älteren Servern mit Live-Kanal alle 2 Minuten.
  Alles andere (Mit mir geteilt, Glocke, Chats, Heute, Entwürfe) weiter jede Minute; ohne Live-Kanal wie bisher alles
  jede Minute, beim Wiederverbinden (Netzwechsel, Aufwachen) wird sofort nachgeholt. Die Seitenliste wird nur noch
  bei Änderungen in den Zwischenspeicher geschrieben (bisher jede Minute komplett).
- **Minutentakt zuverlässig:** Der Takt prüfte „App im Vordergrund?“ mit dem Stand vom Öffnen des Fensters – war die
  App da noch nicht aktiv, fiel der Abgleich im Vordergrund ganz aus. Jetzt gilt der aktuelle Zustand.
- **Seitenbaum per Abgleich statt immer ganz:** Mit Servern ab 2.2 holt die App nach `notes.tree`, im Takt, beim
  Wiederverbinden und beim Start (aus dem Zwischenspeicher) nur noch, was sich seit ihrem letzten Stand geändert hat
  (`GET /api/notes?since=…`), und arbeitet es in die Liste ein – statt jedes Mal den ganzen Baum zu laden. Ohne
  gültigen Stand (erste Anmeldung, nach Abmelden, Konto- oder Serverwechsel, Live-`reset`, abgelehnter oder
  abweichender Stand, spätestens einmal am Tag) kommt die ganze Liste mit Stand (`?delta=1`); `full: true` vom
  Server ersetzt die Liste jederzeit. Ältere Server (Antwort ist eine Liste) laufen unverändert wie bisher. Der
  Zwischenspeicher hält jetzt die eingearbeitete Liste (gleiches Format wie bisher) und daneben ihren Stand, der nur
  für denselben Server und dasselbe Konto gilt. Widgets und Teilen-Erweiterung sind nicht betroffen (eigene
  App-Endpunkte); Spotlight bekommt wie bisher nur die geänderten Einträge.

### Geändert (Android)
- **Weniger Datenvolumen und schnellere Reaktion bei großen Konten:** Die App lädt die komplette Seitenliste (bei
  vielen Datenbank-Einträgen mehrere MB) nicht mehr nach jeder Aktion neu. Eine neue eigene Seite (Seitenleiste
  „+“, „+“ an einer Seite, Konfliktkopie) wird gezielt geholt und direkt eingefügt, „In den Papierkorb“ und
  „Archivieren“ entfernen die Seite samt Unterseiten sofort aus der Liste – mit denselben Daten wie nach einem
  Neuladen. Der regelmäßige Abgleich im Vordergrund läuft wie bisher jede Minute, solange der Live-Kanal nicht
  verbunden ist. Mit Live-Kanal meldet der Server (ab 2.2, Ereignis `notes.tree`) anderswo angelegte, geänderte,
  verschobene, gelöschte oder archivierte Seiten sofort – die App holt dann nur diese Seiten nach (bei Verschieben,
  Papierkorb, Archiv oder vielen Seiten die ganze Liste); der Abgleich alle 5 Minuten bleibt als Sicherheitsnetz. Der seltene Takt gilt erst, nachdem in dieser Anmeldung tatsächlich ein `notes.tree` angekommen ist (nicht anhand der Serverversion – Testserver melden schon 2.2.0, schicken das Ereignis aber evtl. noch nicht); bis dahin und nach Abmelden oder Serverwechsel weiter jede Minute. „Mit mir geteilt“, Glocke, Chats und Heute werden unabhängig davon weiter jede Minute abgeglichen (Gruppenwechsel oder Verschieben aus geteilten Bäumen lösen nicht immer ein Ereignis aus). `notes.tree` mit `full: true` lädt die ganze Liste; `mixed` wird anhand von `ops` ausgewertet, unbekannte Arten wie eine Änderung (ganze Liste). Beim
  Zurückholen der App und nach einer Unterbrechung des Live-Kanals (Netzwechsel, Aufwachen) wird wie bisher sofort
  abgeglichen. Gleichzeitige Anstöße (Start, Takt, Ziehen zum Aktualisieren, Live „reset“) laden die Liste nur
  einmal. Seitenbaum und Datenbank-Zeilen werden im Hintergrund aufbereitet (kein Ruckeln bei großen Listen).
  Antworten kommen komprimiert an, sobald der Server Kompression anbietet.
- **„+“ (Neue Seite) legt nichts doppelt an:** Während die Seite angelegt wird, zeigt der Knopf einen Fortschritt
  und ist gesperrt – mehrfaches Tippen erzeugt keine weiteren Seiten.

### Behoben (iOS/iPadOS/macOS)
- **Titelbild erscheint sofort:** Ein neu gewähltes Titelbild (Fotos) steht jetzt sofort da, noch während es
  hochgeladen wird – vorher blieb der Bereich oben leer, bis das verkleinerte Bild vom Server kam (bei langsamer
  Verbindung oder großen Fotos sekundenlang; brach der Abruf ab, sogar bis zum erneuten Öffnen der Seite). Bilder aus
  Immich oder von anderen Geräten zeigen beim Laden einen Fortschritt, beim Wechseln bleibt das alte Bild bis zum
  neuen stehen, ein abgebrochener Abruf wird wiederholt. Entfernen und „Neu positionieren“ wirken sofort (bei einem
  Fehler kommt der alte Stand zurück).
- **Titelbild blieb in der App dauerhaft leer (z. B. aus Immich):** Gespeichert wurde es richtig (das Web zeigte es),
  aber die App gab das Laden des Bildes nach 20 Sekunden auf – bei langsamer Verbindung, großen Bildern oder wenn
  der Server die Vorschau erst erzeugen muss, also bei jedem Öffnen erneut. Bilder dürfen jetzt bis 90 Sekunden
  laden, ein Fehlschlag wird automatisch wiederholt, danach bietet das Titelbild „Erneut versuchen“ an; ein
  unbrauchbarer Eintrag im Bildspeicher wird verworfen. Eigene Fotos für Titelbild/Symbol werden vor dem Hochladen
  passend verkleinert (Titelbild höchstens 3000 px, Symbol 640 px, nach EXIF gedreht, HEIC als JPEG) – ein
  iPhone-Foto mit 24/48 MP musste vorher in voller Größe hoch (Grenze des Servers: 10 MB).
- **Symbol lässt sich wieder ändern:** Bei Seiten mit Titelbild landete ein Tippen auf den oberen Teil des Symbols
  (der über dem Titelbild liegt) im Titelbild – statt der Symbol-Auswahl erschien nur die Leiste „Ändern |
  Neu positionieren | Entfernen“. Jetzt öffnet das ganze Symbol (Emoji oder Bild) die Auswahl; neu sind dort und im
  Kontextmenü (lange drücken bzw. Rechtsklick) „Zufällig“ und „Symbol entfernen“ wie im Web. Ein neues Bild-Symbol
  erscheint sofort. Auf gesperrten Seiten erscheint beim Antippen von Symbol oder Titelbild ein kurzer Hinweis
  („Die Seite ist gesperrt …“) statt stillem Nichtstun.
- **Schaltflächen „+ Neuer Eintrag“ reagieren sofort und legen nichts doppelt an:** Ein Tippen auf eine
  Schaltfläche, die einen Datenbank-Eintrag anlegt (z. B. „+ NewToDo“ auf dem Dashboard), zeigte bis zum Öffnen des
  neuen Eintrags keine Reaktion – die App lud vorher die komplette Seitenliste samt Freigaben neu, was bei langsamer
  Verbindung Sekunden dauerte. Wer deshalb mehrfach tippte, bekam mehrere Einträge. Jetzt zeigt der Knopf sofort
  einen Fortschritt und ist gesperrt, bis die Aktion durch ist; der neue Eintrag öffnet direkt (Titel ohne Vorlage
  wird zum Schreiben fokussiert, wie im Web), die Seitenliste lädt still dahinter. Fehler erscheinen unter dem Knopf.
  Titel-Platzhalter `{date}`/`{fecha}` funktionieren wie im Web. Schaltflächen bleiben auf gesperrten Seiten
  bedienbar (wie im Web); mit Leserecht (Lesen/Kommentieren) sind sie deaktiviert.

### Behoben (Android)
- **Kopplungslink bei bestehender Anmeldung fragt immer nach:** Wurde ein `saga://pair`-Link (QR-Code, „In der App
  öffnen“) erneut geöffnet – etwa nachdem die Rückfrage abgebrochen wurde –, passierte in der angemeldeten App
  nichts. Jetzt erscheint wie unter iOS jedes Mal „Mit diesem Server koppeln?“ mit dem Hinweis, welches Konto bzw.
  welcher Server abgemeldet wird (bei laufender App und beim Start per Link). „Koppeln“ wechselt wie ein neuer
  QR-Code das Konto (Seiten, Seitenbaum-Zwischenspeicher und Abgleich-Stand des alten Kontos werden verworfen),
  „Abbrechen“ lässt alles, wie es ist. Ein alter Link, den Android nach einem App-Update erneut zustellt, wirkt
  weiterhin nicht noch einmal; ungültige Links melden wie bisher einen Fehler.

### Geändert (Linux)
- **Weniger Datenvolumen und schnellere Reaktion bei großen Konten:** Die App lädt die komplette Seitenliste (bei
  vielen Datenbank-Einträgen mehrere MB) nicht mehr nach jeder Aktion neu. Neue eigene Seiten und
  Datenbank-Einträge (Seitenleiste, „Neue Unterseite“, Block „Seite“/„Neue Datenbank“, „+ Neu“ in Datenbanken,
  Schaltflächen ohne Vorlage) werden gezielt geholt und direkt eingefügt; „In den Papierkorb“ und „Archivieren“
  entfernen die Seite samt Unterseiten sofort aus der Liste; Verschieben zeigt die neue Stelle sofort – jeweils mit
  denselben Daten wie nach einem Neuladen. Der regelmäßige Abgleich bei aktivem Fenster läuft wie bisher jede
  Minute, solange der Live-Kanal nicht verbunden ist. Mit Live-Kanal meldet der Server (ab 2.2, Ereignis
  `notes.tree`) anderswo angelegte, geänderte, verschobene, gelöschte oder archivierte Seiten sofort – die App holt
  dann nur diese Seiten nach (bei Verschieben, Papierkorb, Archiv oder vielen Seiten die ganze Liste); der Abgleich
  alle 5 Minuten bleibt als Sicherheitsnetz. Der seltene Takt gilt erst, nachdem in dieser Anmeldung tatsächlich ein
  `notes.tree` angekommen ist (nicht anhand der Serverversion – Testserver melden schon 2.2.0, schicken das Ereignis
  aber evtl. noch nicht); bis dahin und nach Abmelden oder Serverwechsel weiter jede Minute. „Mit mir geteilt“,
  Glocke, Chats und Heute werden unabhängig davon weiter jede Minute abgeglichen (Gruppenwechsel oder Verschieben
  aus geteilten Bäumen lösen nicht immer ein Ereignis aus). `notes.tree` mit `full: true` lädt die ganze Liste;
  `mixed` wird anhand von `ops` ausgewertet, unbekannte Arten wie eine Änderung (ganze Liste). Beim Zurückkehren ins Fenster und nach einer Unterbrechung des Live-Kanals
  (Netzwechsel, Aufwachen) wird wie bisher abgeglichen. Seitenbaum und Liste werden im Hintergrund aufbereitet,
  der Baum entsteht linear statt durch Suchen über alle Seiten (spürbar bei Tausenden Seiten). Die App fragt
  Antworten komprimiert an (gzip) – sobald der Server Kompression anbietet, sinkt das Datenvolumen um rund 90 %.
- **Schaltflächen „+ Neuer Eintrag“ reagieren sofort und legen nichts doppelt an:** Der Knopf zeigt sofort einen
  Fortschritt und ist gesperrt, bis der Eintrag angelegt ist – mehrfaches Klicken erzeugt keine weiteren Einträge
  (wie in iOS/macOS). Fehler erscheinen als Hinweis.

### Schneller (Android)
- **Seitenbaum per Abgleich statt immer ganz:** Wie unter Linux holt die App mit Servern ab 2.2 beim Start, im Takt,
  beim Wiederverbinden und nach Live-Änderungen (`notes.tree`) nur noch das Geänderte (`GET /api/notes?since=…`) und
  arbeitet es ein – ohne Änderung 67 Bytes statt des ganzen Baums (341 Seiten: 70 KB). `notes.tree` für angelegte/
  geänderte Seiten braucht eine kleine Anfrage statt je Seite deren Inhalt. Neu: Die eingearbeitete Liste liegt mit
  ihrem Stand im App-Speicher (`notes-cache`, Format von `GET /api/notes`) – der Seitenbaum steht beim Start sofort da
  (nur für denselben Server und dasselbe Konto), der erste Abgleich holt nur das seitdem Geänderte. Stand verworfen bei
  Abmelden, Anmelden/Kontowechsel, Live „reset“, `notes.tree` mit `full: true`, abgelehntem oder unpassendem Stand und
  spätestens nach einem Tag. Ältere Server (Antwort = Liste) laufen wie bisher (dann kein Zwischenspeicher).

### Schneller (Linux)
- **Seitenbaum per Abgleich statt immer ganz:** Nach Änderungen anderswo (Live `notes.tree`), im Takt, beim
  Wiederverbinden und beim Start holt die App mit Servern ab 2.2 nur noch, was sich seit ihrem letzten Stand geändert
  hat (`GET /api/notes?since=…`), und arbeitet es in die Liste ein – statt jedes Mal den ganzen Baum zu laden. Gemessen
  mit 341 Seiten: ganzer Baum 70 KB (4,6 KB gzip), Abgleich ohne Änderung 67 Bytes, neue/umbenannte Seiten ~0,5 KB,
  Verschieben/Archivieren eines Teilbaums ~6–7 KB; ein Neustart mit Zwischenspeicher lädt 67 Bytes statt 70 KB. Auch
  `notes.tree` für angelegte/geänderte Seiten braucht nur noch eine kleine Anfrage statt je Seite deren ganzen Inhalt.
  Der Zwischenspeicher bleibt die Liste im bisherigen Format (GNOME-Suche liest sie unverändert), dazu eine
  Stand-Datei. Der Stand gilt je Server und Konto und wird bei Abmelden, Anmelden, Kontowechsel, Serverwechsel, Live
  „reset“, `notes.tree` mit `full: true`, abgelehntem oder unpassendem Stand und spätestens nach einem Tag verworfen
  (dann wieder der ganze Baum). Ältere Server (Antwort = Liste) laufen unverändert wie bisher. „Mit mir geteilt“
  kommt weiter aus `GET /api/shared`.

## [2.1.0] – 2026-10-18

Passt zu Saga-Server 2.1. **Die neuen Funktionen brauchen Saga-Server 2.1; ältere Server funktionieren weiter**
(dort arbeiten die Apps wie bisher – ohne Anrufe, Profilbilder, KI-Persona, KI im Chat, Archiv und Löschen von Chats).
Sprachwahl sowie Thai und Russisch in den Apps funktionieren auch mit älteren Servern.

### Neu (alle Apps)
- **Sprache wählbar:** Einstellungen → „Sprache“: Automatisch (Systemsprache), Deutsch, English, Español, ไทย (Thai)
  oder Русский (Russisch) – nur für Saga, die Sprache des Geräts bleibt unverändert. Praktisch an einem fremden
  oder geteilten Gerät: Ein kleiner Sprachumschalter steht schon **vor der Anmeldung** unten im Anmeldebildschirm,
  und das Anmeldefenster des Servers erscheint in derselben Sprache. Fehlermeldungen des Servers folgen der gewählten
  Sprache.
- **Neue Sprachen Thai und Russisch** in allen Apps, mit denselben Begriffen wie Web und Server, richtigen
  Mehrzahlformen im Russischen und Datum im Thai immer nach gregorianischem Kalender (2026 statt 2569).
  **Maschinell übersetzt – Gegenlesen durch Muttersprachler ist sehr willkommen** (gern als Issue).
- **KI mit Namen und Profilbild:** Hat der Admin der KI einen Namen und ein Bild gegeben (z. B. „Marin“), zeigen die
  Apps sie überall, wo es KI-Funktionen gibt: „Frage Marin“, Antworten mit Bild und Namen, „Marin denkt nach …“.
  Ohne Bild erscheint ein neutrales ✦-Symbol; Änderungen des Admins kommen sofort an.
- **KI im Chat – nur auf Zuruf:** Ist die KI in einem Chat erlaubt, steht dort dauerhaft ein Hinweis, was an die KI
  geht: nur Nachrichten mit „`@Marin`“ und höchstens 12 Nachrichten davor, im Klartext an den KI-Dienst – alles andere
  bleibt Ende-zu-Ende-verschlüsselt. Berechtigte schalten das im Chat-Menü ein oder aus. Bei „@“ ist die KI der erste
  Vorschlag; ihre Antwort läuft sichtbar mit und geht danach verschlüsselt an alle. Als KI-Antwort (mit Bild, Name und
  „gefragt von …“) erscheint eine Nachricht nur, wenn der Beleg des Servers passt – sonst mit der Warnung „Als
  KI-Antwort ausgegeben, aber nicht bestätigt“.
- **Chats archivieren und löschen:** „Archivieren“ / „Aus Archiv holen“ (nur für mich) – archivierte Chats stehen
  unten im aufklappbaren Bereich „Archiviert (n)“ und zählen nicht zu den ungelesenen; eine neue Nachricht holt den
  Chat zurück (stummgeschaltete bleiben im Archiv). **„Chat löschen …“** mit „Nur für mich“ oder „Für alle“ (wenn der
  Server es erlaubt, sonst ausgegraut mit Begründung), bei freien Gruppen auf Wunsch zusätzlich „Gruppe verlassen“.
  Gelöscht wird wirklich: Nachrichten, Bilder, Anhänge, Entwurf und Mitteilungen des Chats verschwinden auch aus dem
  Zwischenspeicher – auf allen eigenen Geräten und auch mit dem Wiederherstellungsschlüssel nicht mehr lesbar. Löscht
  jemand anderes den Chat, schließt er sich mit dem Hinweis „<Name> hat den Chat gelöscht.“
- **Audio- und Videoanrufe im Direkt-Chat:** WebRTC direkt zwischen den Geräten, jede Signalisierung mit dem
  Chat-Geräteschlüssel signiert und für das Zielgerät versiegelt (`saga-call/v1`, geprüft mit den Testvektoren des
  Servers); „Ende-zu-Ende verschlüsselt“ erst, wenn der DTLS-Fingerabdruck zur signierten Beschreibung passt.
  Geänderte Sicherheitsnummer: kein Anruf, bis sie geprüft ist. Anruf-Einträge im Chat (Dauer, verpasst, abgelehnt).
- **Profilbilder** überall, wo Personen erscheinen (Chats, Mitglieder, Kommentare, Anwesenheit, Glocke, Teilen,
  Versionen) – nur vom eigenen Server geladen, zwischengespeichert, Initialen als Ersatz; Wechsel erscheinen sofort.
  Eigenes Bild hochladen (runder Zuschnitt mit Zoom), entfernen, Gravatar und „auf veröffentlichten Seiten zeigen“.
- **Anmeldung & Sicherheit:** Stand des zweiten Faktors in den Einstellungen (Passkeys, Authenticator-App, übrige
  Wiederherstellungscodes, Hinweis bei Pflicht durch den Admin), Verwaltung im Browser. Passkey oder Code fragt das
  Browserfenster der Anmeldung ab; Chat „Neu beginnen“ nimmt auch den Code der Authenticator-App.
- **Schnelle Chat-Bilder:** Vorschaubild beim Senden (gemeinsames Format aller Apps und des Webs), im Verlauf nur
  Vorschaubilder in fester Größe, Original erst beim Antippen; Laden und Entschlüsseln im Hintergrund, Cache nur mit
  Ciphertext (200 MB, geleert beim Abmelden). Gemessen mit 300 Bildnachrichten: erster Bildschirm in unter einer
  Sekunde statt 3–5 s, deutlich weniger Speicher.
- **Immich im Chat:** „Anhängen → Aus Immich“ (wenn Immich eingerichtet ist), verschlüsselt gesendet wie jeder Anhang.
- **Bilder einfügen und kopieren:** Bilder aus der Zwischenablage im Chat (als Anhang) und auf Seiten (als Bildblock);
  Bildblöcke kopieren, ausschneiden und in andere Seiten einsetzen (iOS/iPadOS/macOS, Linux).

### iOS, iPadOS, macOS
- **Sprache:** iPhone/iPad über die Systemfunktion je App – der Eintrag „Sprache“ in den Einstellungen zeigt die
  aktuelle Sprache und öffnet Einstellungen-App → Saga → Sprache. Am Mac Auswahl direkt in der App, wirksam nach
  „Jetzt neu starten“. Widget, Teilen-Erweiterungen, Siri-Kurzbefehle und Berechtigungstexte auch auf Thai und Russisch.
- **Anmeldebildschirm:** scrollt in kleinen Fenstern (Sprachwahl bleibt sichtbar), „Abbrechen“ (auch Esc), sobald ein
  Server bekannt ist – danach zeigt Saga die gespeicherten Inhalte mit „Nicht angemeldet · Anmelden“, statt das
  Fenster immer wieder zu öffnen. Am Mac lässt sich das Anmeldeblatt in der Größe ändern.
- Chats archivieren per Wischgeste (iPhone/iPad), Kontextmenü (Mac, iPad) oder Chat-Menü „⋯“; KI-Bild als Knopf in
  der Kopfzeile, „Frage Marin“ auch in der Befehlspalette.
- Klingeln auf iPhone/iPad über **CallKit** (Sperrbildschirm, Anrufliste) und PushKit-VoIP; Mac mit eigenem
  Anruf-Fenster, Klingelton und Mitteilung „Annehmen“/„Ablehnen“. Lautsprecher und Kamera wechseln.
- Bilder aus der Zwischenablage mit ⌘V bzw. „Einsetzen“ (vorher geschah am Mac nichts, auf iPhone/iPad landete ein
  Ersatzzeichen).
- Behoben: Auflegen während „Verbinde …“ bricht wirklich ab (vorher „Besetzt“ bis zum Neustart); Knöpfe bei großer
  Schrift; Saga drängt sich am Mac nicht mehr in den Vordergrund; transparente Profilbilder mit weißem Hintergrund;
  Tagesangaben an Server und Widget immer im gregorianischen Kalender (vorher hätte ein Gerät mit buddhistischem
  Kalender ein falsches Jahr gesendet).

### Android
- **Sprache** wirkt sofort, ohne Neustart; Umschalter (Globus) auf dem Anmeldebildschirm. Ab Android 13 auch unter
  Einstellungen → Apps → Saga → Sprache (beide Wege bleiben gleich).
- Chats archivieren per Wischen nach links, langes Drücken oder Chat-Menü – mit „Rückgängig“.
- Mengenangaben mit richtiger Mehrzahl in allen Sprachen („1 час“, „3 часа“, „5 часов“); Sprachnamen im
  KI-Übersetzen-Menü und Tagesüberschriften im Chat folgen der App-Sprache.
- Klingeln als **Vollbild-Anruf** (auch auf dem Sperrbildschirm) über den Live-Kanal bzw. UnifiedPush; laufender
  Anruf als Vordergrund-Dienst; Weg (direkt/Relais) und Qualität sichtbar.
- **Android 17 im Heimnetz:** Die App erkennt die neue Berechtigung „Geräte in der Nähe“ für Adressen im lokalen Netz,
  erklärt sie und fragt danach (vorher liefen alle Anfragen still in eine Zeitüberschreitung).
- **Notion-Importe:** Datenbank-Zeilen und ihre Eigenschaften sind in der App erreichbar, eingebettete Datenbanken
  und Schaltflächen lesbar.
- Bilder einfügen aus Zwischenablage, Tastatur (GBoard) und per Ziehen; Knopf „Bild einfügen“ auf Seiten.
- APK halb so groß (nur arm64-v8a und armeabi-v7a, 23 statt 50 MB).
- Behoben: Dunkelmodus in Datenbank-Blöcken, Videobild nicht mehr beschnitten, Kontowechsel im Browser, Datumstrenner
  im Chat, Profilbilder mit Transparenz.

### Linux
- **Sprache:** Einstellungen → Allgemein → Sprache, wirksam nach „Jetzt neu starten“ (die App speichert vorher).
  Desktop-Eintrag und Software-Center-Beschreibung auch auf Thai und Russisch; Datumswörter im Editor verstehen
  „завтра в 9:00“, „в пятницу“, „พรุ่งนี้“ usw. Für Thai empfiehlt das RPM eine Thai-Schrift (Noto Sans Thai).
- Chats archivieren im Chat-Menü und im Kontextmenü der Chatliste (Rechtsklick, Menü-Taste bzw. Umschalt+F10);
  bei „@“ übernimmt Tab den KI-Vorschlag.
- Eingehende Anrufe klingeln in der App (Leiste im Fenster, Desktop-Mitteilung, auch über UnifiedPush);
  **Annehmen und Anrufen öffnen das Gespräch im Standardbrowser**.
- Chat-Bilder: 300 Bildnachrichten nach 0,3 s statt 5 s, Speicher 240 MB statt über 2,3 GB (vorher brach die App
  nach 150 Bildern ab).
- Einfügen aus der Zwischenablage (Strg+V): Bilder und Dateien im Chat und auf Seiten.
- Behoben: Start ohne Netz lädt KI, Anrufen, Konto und Glocke nach; Klingel-Leiste im schmalen Fenster lesbar;
  HEIC nur mit passender Bildbibliothek.

### Bekannte Grenzen
- **Thai und Russisch** sind maschinell übersetzt – Verbesserungen von Muttersprachlern sind willkommen.
- **Sprachwechsel** am Mac und unter Linux gilt erst nach einem Neustart der App (die App bietet ihn direkt an).
- **Linux:** Anrufe laufen im Browser (die App klingelt und öffnet das Gespräch dort).
- **Android:** Im Hintergrund klingelt Saga nur mit einem UnifiedPush-Verteiler (z. B. ntfy); ohne nur bei offener App.
- **iPhone/iPad:** Klingeln über CallKit/VoIP braucht einen APNs-Schlüssel am Server (Admin → Mitteilungen); ohne
  klingelt es nur bei offener App.
- Anrufe nur zu zweit (keine Gruppenanrufe), ohne TURN-Server am Saga-Server nicht in allen Netzen.

## [2.0.0] – 2026-10-15

Passt zu Saga-Server 2.0. **Die neuen Funktionen brauchen Saga-Server 2.0; ältere Server funktionieren weiter**
(dort arbeiten die Apps wie bisher).

### Neu (alle Apps)
- **Teilen und Kommentare:** Seiten mit Personen und Gruppen teilen (Lesen, Kommentieren, Bearbeiten), „Mit mir
  geteilt“, Kopfzeile „Geteilt von …“, Kommentare am Block mit Antworten und „Erledigt“.
- **Live-Kanal und Benachrichtigungen:** Glocke mit Ungelesen-Zahl und Einstellungen je Art; auf Seiten „… ist auch
  hier“ / „… bearbeitet gerade“; Änderungen anderer werden still nachgeladen (sonst Hinweis mit „Neu laden“).
- **Chats mit Ende-zu-Ende-Verschlüsselung** (libsodium, Format v1, geprüft mit den Testvektoren des Servers):
  Einrichtung mit Wiederherstellungsschlüssel, neues Gerät per 20-stelligem Code bestätigen oder wiederherstellen,
  Sicherheitsnummer mit QR-Code und Warnung bei Wechsel, Direkt-, Gruppen-, Seiten-Chats und freie Gruppen,
  Antworten, verschlüsselte Anhänge, „Chats & Geräte“. Private Schlüssel bleiben auf dem Gerät.
- **Mitteilungen**, nie mit Inhalten: Bereiche, Namen, Ruhezeiten, Test, Geräteliste.
- **KI-Assistent** (wenn der Server ihn anbietet): „Frag deine Seiten“ mit Quellen und „Diese Seite“
  (zusammenfassen, Aufgaben vorschlagen, Text verbessern, übersetzen) – übernommen wird nur nach Klick.
- **Föderation:** Seiten anderer Saga-Server unter „Mit mir geteilt“ (lesen, kommentieren, mit Bearbeiten Titel und
  Inhalt ändern), Teilen an `name@server`.

### Je Plattform
- **iOS, iPadOS, macOS:** Chats über swift-sodium; Mitteilungen über Apple Push (iOS/iPadOS; am Mac optional, braucht
  ein Bereitstellungsprofil mit Push; der Server-Admin trägt einen APNs-Schlüssel ein).
- **Android:** Chats über lazysodium-android; Mitteilungen über UnifiedPush (z. B. ntfy, ohne Google FCM),
  Ende-zu-Ende-verschlüsselt (RFC 8291); Live nur im Vordergrund; Seiten-IDs jetzt 64-Bit.
- **Linux:** Chats über PyNaCl; Mitteilungen über UnifiedPush (D-Bus, z. B. KUnifiedPush mit ntfy) auch bei
  geschlossener App, sonst Desktop-Mitteilung, solange Saga offen ist.

### Behoben
- **Alle:** Entwürfe gehen offline nicht mehr verloren und werden nachgesendet; nach Abmelden/Kontowechsel öffnet
  sich nicht mehr die Startseite des alten Kontos; nicht gespeicherter Geräte-Schlüssel führt zu einem Hinweis statt
  stiller Abmeldung (BUG-020, BUG-060, BUG-100, BUG-104).
- **iOS, iPadOS, macOS:** Tastaturleiste erreicht alle Editor-Funktionen und verdeckt weder Schreibzeile noch
  „Kommentieren“; große Schrift sprengt die Seite nicht mehr; Anmelden prüft erst die Serveradresse;
  Kommentar-Benachrichtigung öffnet die Kommentare auch bei offener Seite; kleinere Korrekturen in Einstellungen,
  Menüleiste und Seitenkopf (BUG-018, BUG-019, BUG-058–064, BUG-101–105).
- **Android:** keine Abstürze mehr im Chat (Nachladefehler, große Dateien, Kopplung ohne Netz); Chat-Einrichtung,
  Kopplung und Entwürfe überstehen Drehen und Prozess-Tod; entschlüsselte Anhänge nur kurz im Cache; Teilen „als
  Aufgabe“ speichert den Text; Netzwerkfehler ohne interne Adressen; Mitteilungs-Links nur aus eigenen Mitteilungen;
  bessere Lesbarkeit bei großer Schrift und mit TalkBack (BUG-003–005, BUG-021–025, BUG-065–074, BUG-106–112).
- **Linux:** Chat-Schlüssel auch ohne Schlüsselbund-Dienst, Konflikt-Dialog nicht mitten im Tippen, Kommentar-Leiste
  live, Kontowechsel am selben Server, Esc in Suchdialogen, schmale Fenster; RPM verlangt gobject-introspection und
  PyNaCl ab 1.5 (BUG-006, BUG-026–031, BUG-075–082, BUG-113–117).

## [1.2.0] – 2026-10-14

Passt zu Saga-Server 1.2. Enthält auch alles, was für 1.1.0 vorgesehen war (1.1.0 wurde nicht separat veröffentlicht).

### Neu
- **Seiten veröffentlichen** (braucht Saga-Server 1.2) in allen Apps: Seitenmenü „Veröffentlichen …“ mit
  öffentlichem Namen, Adresse, Unterseiten, Suchmaschinen, Profilseite, Link kopieren/öffnen und „Veröffentlichung
  beenden“; Hinweis „Öffentlich“ im Seitenkopf; „Öffentlicher Name“ unter Einstellungen → Konto.
  Fehlermeldungen des Servers kommen in der App-Sprache (Accept-Language).
  Dialog auf allen Plattformen gleich: Schalter → Link (solange privat gedämpft; bei Profilseite mit Profiladresse)
  → Adresse („Adresse ändern“ erst bei abweichender Eingabe) → Optionen → „Veröffentlichung beenden“; Schalter statt
  Häkchen, Fehler direkt am Feld, einheitliche Rückfragen mit Titel. Android-Seitenmenü: „App-Link kopieren“ und
  „Im Web-Editor öffnen“.
- **Drei Sprachen:** Alle Apps auf Deutsch, Englisch und Spanisch (iOS/macOS String Catalogs, Linux gettext,
  Android strings.xml mit Sprache je App). Andere Systemsprachen fallen auf Englisch zurück.
- **Android:** Teilen-Ziel („Teilen → Saga“), Seitenmenü mit Archivieren und Papierkorb, Rückgängig beim Abhaken,
  eigene Zertifizierungsstellen (z. B. für den eigenen Server).
- Einheitliche Dialoge für Kopplung, Konflikt, Entwurf und Offline in allen Apps.

### Sicherheit
- Kopplungslinks (`saga://pair`) werden erst nach einer Rückfrage mit Zielserver übernommen, nur über https.
  Der Server wird erst nach erfolgreicher Kopplung gewechselt.
- Geräte- und App-Schlüssel sind an den Server gebunden. Ein Serverwechsel meldet sauber ab.
- iOS: Widget-Schlüssel liegt im Schlüsselbund statt in der App-Gruppe.

### Behoben
- Speichern verliert keine Eingaben mehr: Speicherungen laufen nacheinander, ein Konflikt (409) wird als Konflikt
  gezeigt statt verworfen, Entwürfe bleiben je Server und Konto erhalten, Schließen wartet aufs Speichern.
- Android: Haken in „Heute“ wird gespeichert, schnelles Tippen verdreht keine Zeichen mehr.
- iOS: Tabellen-Block überschreibt keine Tabellen mehr und behält die Formatierung.
- Anmeldung im Browser abgebrochen: Die Apps zeigen einen Hinweis statt still zum Start zurückzukehren.
- Dienst-Symbole im Dunkelmodus sind wieder gut sichtbar (helle Plakette).

### Verbessert
- Linux: Editor ändert nur betroffene Blöcke (schnell auch bei langen Seiten), Schreib-Warteschlangen,
  Seitenleiste per Tastatur und Screenreader bedienbar.
- iOS: Beschriftungen für Symbol-Knöpfe (VoiceOver), Ansichtsmenü für Datenbanken auf dem iPhone, weniger Neuzeichnen.
- Tests: Linux 56 (im Container), Android 64, iOS-Logik 70.

## [1.0.0] – 2026-10-13

Erste öffentliche Version der nativen Apps für einen eigenen [Saga](https://github.com/yggdrasil-sh/saga)-Server.

### Neu
- **iOS/iPadOS und macOS** (SwiftUI, WidgetKit): Seiten, Datenbanken, Aufgaben und Termine nativ anzeigen und
  bearbeiten. Anmeldung mit Serveradresse oder per QR-Code aus „Apps & Geräte“.
- **Linux/GNOME** (GTK4 + libadwaita): dieselben Bereiche, einklappbare Seitenleiste, GNOME-Suche.
- **Android** (Kotlin, Jetpack Compose): Heute, Seiten, Aufgaben, Termine, Dienste und Suche; Anmeldung mit
  Serveradresse oder per QR-Code.

### Downloads
- macOS als signierte und von Apple beglaubigte DMG.
- Linux als RPM (Fedora, AlmaLinux/RHEL 10 mit EPEL) und als Flatpak.
- Android als signierte APK.
