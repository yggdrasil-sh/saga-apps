"""Geheimnisse des Displays: Ed25519-Schluessel der Kopplung und sgr_-Token.

Speicher (Konfiguration geheimnisse.speicher):
  systemd-creds  verschluesselt mit "systemd-creds --user" (an den Dienst-Benutzer gebunden; TPM2, wenn vorhanden -
                 sonst der Schluessel des Rechners). Die Ausgabe geht ueber stdout, die Datei <name>.cred schreibt dieser
                 Dienst selbst mit 0600. Der Name ist in der Datei gebunden (--name), eine umbenannte Datei entschluesselt nicht.
  datei          Klartext in <name>.geheim, 0600, im Zustandsordner (0700).
  auto           systemd-creds, wenn ein Probelauf (verschluesseln + entschluesseln) klappt, sonst datei.
Lesen versucht beide Formen (Wechsel des Speichers ohne neue Kopplung); Schreiben entfernt die jeweils andere.
Werte und Inhalte erscheinen nie in Logs."""
import os
import shutil
import subprocess

TOKEN = "token"
SCHLUESSEL = "schluessel"
_NAMEN = (TOKEN, SCHLUESSEL)
TIMEOUT_S = 20


class Unlesbar(OSError):
    """Ein Geheimnis liegt vor, ist aber gerade nicht lesbar (z. B. systemd-creds/TPM beim Start noch nicht bereit)."""


def _schreiben_0600(pfad, daten):
    tmp = pfad + ".neu"
    try:
        os.unlink(tmp)
    except FileNotFoundError:
        pass
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(daten)
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    os.replace(tmp, pfad)
    _ordner_sichern(os.path.dirname(pfad) or ".")


def _ordner_sichern(ordner):
    """Verzeichniseintrag auf den Datentraeger bringen (Strom weg direkt nach dem Speichern darf das Token nicht verlieren).
    Best effort: Die Datei selbst ist schon gesichert und ersetzt. Kann das Dateisystem Verzeichnisse nicht sichern
    (z. B. EINVAL), ist das kein Grund, das Speichern scheitern zu lassen - sonst bliebe etwa eine alte .geheim-Datei liegen."""
    try:
        fd = os.open(ordner, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _weg(pfad):
    try:
        os.unlink(pfad)
    except FileNotFoundError:
        pass


class Speicher:
    def __init__(self, ordner, art="auto", creds_bin=None, log=print):
        self.ordner = ordner
        self.creds_bin = creds_bin or shutil.which("systemd-creds") or "/usr/bin/systemd-creds"
        self.log = log
        os.makedirs(ordner, mode=0o700, exist_ok=True)
        if art == "auto":
            art = "systemd-creds" if self._creds_probe() else "datei"
        if art not in ("systemd-creds", "datei"):
            raise ValueError(art)
        self.art = art
        self.log(f"saga-raum: Geheimnisse ueber {art}")

    # --- systemd-creds -------------------------------------------------------------------------------------------
    def _creds(self, args, eingabe):
        if not os.path.exists(self.creds_bin):
            raise OSError("systemd-creds fehlt")
        r = subprocess.run([self.creds_bin, "--user", *args], input=eingabe, capture_output=True, timeout=TIMEOUT_S,
                           env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
        if r.returncode != 0:
            raise OSError(f"systemd-creds rc={r.returncode}")      # stderr nicht weitergeben (koennte Inhalte nennen)
        return r.stdout

    def _encrypt(self, name, daten):
        return self._creds([f"--name=saga-raum-{name}", "encrypt", "-", "-"], daten)

    def _decrypt(self, name, blob):
        return self._creds([f"--name=saga-raum-{name}", "decrypt", "-", "-"], blob)

    def _creds_probe(self):
        try:
            return self._decrypt("probe", self._encrypt("probe", b"saga-raum")) == b"saga-raum"
        except (OSError, subprocess.SubprocessError):
            return False

    # --- Schnittstelle -------------------------------------------------------------------------------------------
    def _pfade(self, name):
        if name not in _NAMEN:
            raise ValueError(name)
        return os.path.join(self.ordner, name + ".cred"), os.path.join(self.ordner, name + ".geheim")

    def schreiben(self, name, daten):
        if isinstance(daten, str):
            daten = daten.encode("utf-8")
        cred, datei = self._pfade(name)
        if self.art == "systemd-creds":
            _schreiben_0600(cred, self._encrypt(name, daten))
            _weg(datei)
        else:
            _schreiben_0600(datei, daten)
            _weg(cred)

    def lesen(self, name):
        """-> bytes oder None (fehlt oder nicht lesbar - dann gilt das Geheimnis als nicht vorhanden)."""
        cred, datei = self._pfade(name)
        if os.path.exists(cred):
            try:
                with open(cred, "rb") as f:
                    return self._decrypt(name, f.read())
            except (OSError, subprocess.SubprocessError) as ex:
                self.log(f"saga-raum: {name} nicht entschluesselbar ({type(ex).__name__})")
        if os.path.exists(datei):
            try:
                with open(datei, "rb") as f:
                    return f.read()
            except OSError as ex:
                self.log(f"saga-raum: {name} nicht lesbar ({type(ex).__name__})")
        return None

    def loeschen(self, name):
        for p in self._pfade(name):
            _weg(p)

    def vorhanden(self, name):
        return any(os.path.exists(p) for p in self._pfade(name))
