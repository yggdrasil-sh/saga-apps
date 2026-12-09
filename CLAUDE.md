# Arbeitsregeln für Claude Code in diesem Repo

Gilt für Sitzungen und Agenten. Die Rollen stehen in `.claude/agents/`. Das Repo ist öffentlich.

## Vor dem Push

- Gezielte Vorab-Prüfungen (Unit-Tests, Builds, `grep`) müssen erfolgreich laufen. Scheitert eine, auch nur an einem falschen Pfad, wird nicht gepusht.
- Gepusht wird nur nach GRÜN eines unabhängigen Prüfers, der die Änderung nicht selbst gebaut hat. Endzahlen der Testläufe selbst abwarten.
- GRÜN ist keine Push-Freigabe für Agenten: Agenten committen und pushen nur mit ausdrücklichem Auftrag, sonst pusht die Hauptsitzung.
- Wird dasselbe Muster auf mehreren Plattformen behoben (iOS, Android, Linux, Web), erst alle Prüfungen abwarten und den Prüfern die Geschwister-Commits zum Vergleich mitgeben. Erst danach pushen.
- Commit-Identität nach jedem `commit --amend`, `rebase` oder `cherry-pick` prüfen: `git log --format='%an <%ae> | %cn <%ce>' origin/main..HEAD`. Autor und Committer sind immer die Projekt-Identität `yggdrasil-sh`, nie ein lokaler Name. `--amend` nur mit `-c user.name=… -c user.email=…`.
- Hinzugefügte Zeilen und Commit-Nachrichten auf private Namen, Hostnamen und IP-Adressen prüfen. In Tests keine echten Namen oder Adressen.

## Git

- `cherry-pick` einzeln, nie als Folge `A B C`: Ein `--abort` beim Konflikt in C setzt alles auf den Stand vor A zurück. Danach mit `git diff <geprüfter-branch> HEAD -- <ordner>` gegen die geprüften Stände vergleichen.
- Kein Force-Push.

## Bauen

- Mac nur headless. Vor `xcodebuild` oder Gradle die Build-Sperre `mkdir /tmp/saga-mac-build.lock` setzen, danach `rmdir`, auch bei Fehlern.
- `xcodegen generate` erzeugt das Xcode-Projekt, es wird nicht eingecheckt.

## Agenten

- Prüfer-Aufträge enthalten konkrete Risikofragen (Datenverlust, Schlüssel löschen, Konto-Vermischung, weitere Wege zum selben Ziel, Verhalten alter App-Versionen). Die erste Frage lautet: Ist der beschriebene Fall mit echten Servern und Versionen überhaupt erreichbar? Wenn nein, nichts bauen, sondern melden.
- Vor einem Schlussbericht prüfen, ob noch Agenten, Builds oder Hintergrund-Läufe arbeiten, und fertige beenden.
- Keine Paketinstallation (`dnf`, `pip`, `brew`, `npm` und Ähnliches) ohne ausdrückliches OK des Projektinhabers, auch nicht auf Testmaschinen. Fehlt ein Werkzeug: anhalten, im Bericht nennen und fragen.
