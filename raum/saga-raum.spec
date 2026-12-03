Name:           saga-raum
Version:        %{raum_version}
Release:        %{raum_release}%{?dist}
Summary:        Saga room display service (pairing, idle screen, local web UI)
Summary(de):    Saga-Raumdisplay: Dienst für Kopplung, Ruhezustand und lokale Oberfläche
# Schriften der Themes (ui/schriften, Lizenztexte daneben): OFL-1.1
License:        AGPL-3.0-only AND OFL-1.1
URL:            https://github.com/yggdrasil-sh/saga-apps
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  python3
BuildRequires:  systemd-rpm-macros
Requires:       python3 >= 3.11
# HTTPS-Client und lokale Oberflaeche (Fedora: python3-aiohttp)
Requires:       python3dist(aiohttp)
# Ed25519 fuer die Kopplung (Fedora: python3-cryptography)
Requires:       python3dist(cryptography)
# QR-Code der Kopplung als SVG, ohne Pillow (Fedora: python3-qrcode; segno ginge auch, gibt es aber nicht als RPM)
Requires:       python3dist(qrcode)
# Antworten ohne Stimme stehen als Text da, auch in Thai (Fedora: google-noto-sans-thai-vf-fonts; Bugs-DB 3022)
Requires:       font(notosansthai)
# Geheimnisse ueber "systemd-creds --user" (systemd >= 256); aeltere Systeme: Datei mit 0600
Requires:       systemd
Recommends:     systemd >= 256
# Benutzer saga-raum und Gruppe saga-raum-audio kommen aus %%{_sysusersdir}/saga-raum.conf (rpm >= 4.19)
# Audio-Helfer (User-Dienst): arecord/aplay mit dem ALSA-Plugin fuer PipeWire
Recommends:     alsa-utils
Recommends:     pipewire-alsa
# Sprach-Rechner (Wake Word, Whisper, Piper) als eigenes Paket
Recommends:     saga-raum-rechner
# Kiosk-Start (saga-raum-kiosk.service, nicht automatisch eingeschaltet) und Pegel (wpctl aus wireplumber)
Recommends:     cage
Recommends:     firefox
Recommends:     wireplumber

%description
Background service of the Saga room display (kiosk tablet). It pairs the
display with a Saga account via QR code and comparison symbols, keeps the
device key and the access token (systemd-creds, TPM2 if available), talks
HTTPS only to the configured Saga server and serves the display UI on
http://127.0.0.1 with its own on-screen keyboard. The browser never holds
a token.

%description -l de
Hintergrunddienst des Saga-Raumdisplays (Kiosk-Tablet). Er koppelt das
Display per QR-Code und Vergleichssymbolen mit einem Saga-Konto, hält den
Geräteschlüssel und das Zugangs-Token (systemd-creds, TPM2 wenn vorhanden),
spricht HTTPS nur mit dem eingestellten Saga-Server und liefert die
Oberfläche mit eigener Bildschirmtastatur unter http://127.0.0.1 aus.
Der Browser hält nie ein Token.

%prep
%setup -q

%build

%install
install -d %{buildroot}%{_datadir}/saga-raum
cp -a saga_raum %{buildroot}%{_datadir}/saga-raum/
install -Dm755 data/saga-raum %{buildroot}%{_libexecdir}/saga-raum/saga-raum
install -Dm644 data/saga-raum.service %{buildroot}%{_unitdir}/saga-raum.service
install -Dm644 data/saga-raum.sysusers %{buildroot}%{_sysusersdir}/saga-raum.conf
install -Dm755 data/saga-raum-audio %{buildroot}%{_libexecdir}/saga-raum/saga-raum-audio
install -Dm644 data/saga-raum-audio.service %{buildroot}%{_userunitdir}/saga-raum-audio.service
install -Dm755 data/saga-raum-kiosk %{buildroot}%{_libexecdir}/saga-raum/saga-raum-kiosk
install -Dm644 data/saga-raum-kiosk.service %{buildroot}%{_unitdir}/saga-raum-kiosk.service
install -Dm755 data/saga-raum-pegel %{buildroot}%{_libexecdir}/saga-raum/saga-raum-pegel
install -Dm644 data/saga-raum-pegel.service %{buildroot}%{_userunitdir}/saga-raum-pegel.service
install -Dm755 data/saga-raum-licht %{buildroot}%{_libexecdir}/saga-raum/saga-raum-licht
install -Dm644 data/saga-raum-licht.service %{buildroot}%{_userunitdir}/saga-raum-licht.service
install -Dm644 data/modelle.sha256 %{buildroot}%{_datadir}/saga-raum/modelle.sha256
install -Dm644 data/raum.toml.example %{buildroot}%{_sysconfdir}/saga-raum/raum.toml
python3 -m compileall -q -d %{_datadir}/saga-raum %{buildroot}%{_datadir}/saga-raum

%check
test "$(ls %{buildroot}%{_datadir}/saga-raum/saga_raum/ui/siegel/*.svg | wc -l)" -eq 36
test -s %{buildroot}%{_datadir}/saga-raum/saga_raum/ui/index.html
test -s %{buildroot}%{_datadir}/saga-raum/saga_raum/ui/tastatur/de.json
# Themes (Bugs-DB 3027): Schriften liegen lokal im Paket (OFL), das Display laedt nichts aus dem Netz
test "$(ls %{buildroot}%{_datadir}/saga-raum/saga_raum/ui/schriften/*.woff2 | wc -l)" -eq 4
# IM Fell English unveraendert (Reserved Font Name im name-Table, ein Subset duerfte den Namen nicht tragen)
test -s %{buildroot}%{_datadir}/saga-raum/saga_raum/ui/schriften/IMFeENrm28P.ttf
test "$(ls %{buildroot}%{_datadir}/saga-raum/saga_raum/ui/schriften/OFL-*.txt | wc -l)" -eq 5
if grep -q "fonts.googleapis\|fonts.gstatic" %{buildroot}%{_datadir}/saga-raum/saga_raum/ui/*.css %{buildroot}%{_datadir}/saga-raum/saga_raum/ui/*.html; then exit 1; fi
test "$(grep -c '^[0-9a-f]\{64\}  ' %{buildroot}%{_datadir}/saga-raum/modelle.sha256)" -eq 9
# Symbol-Testvektor der Spezifikation v1 (braucht nur hashlib)
PYTHONPATH=%{buildroot}%{_datadir}/saga-raum python3 -c "from saga_raum import siegel; assert siegel.symbole(bytes.fromhex('d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a'), 'K7Q4MX') == ['terminal', 'krone', 'welle', 'schild']"

%post
%systemd_post saga-raum.service
%systemd_user_post saga-raum-audio.service
%systemd_post saga-raum-kiosk.service
%systemd_user_post saga-raum-pegel.service
%systemd_user_post saga-raum-licht.service

%preun
%systemd_preun saga-raum.service
%systemd_user_preun saga-raum-audio.service
%systemd_preun saga-raum-kiosk.service
%systemd_user_preun saga-raum-pegel.service
%systemd_user_preun saga-raum-licht.service

%postun
%systemd_postun_with_restart saga-raum.service
# Kiosk beim Update nicht neu starten (der Bildschirm wuerde kurz schwarz); neuer Stand ab dem naechsten Start
%systemd_postun saga-raum-kiosk.service
# saga-raum-licht bewusst ohne %%systemd_user_postun_with_restart (Ticket 3078): sein Beenden stellt die
# Ausgangshelligkeit her - nachts waere das Display bei jedem Update einige Sekunden hell. Neuer Stand ab dem naechsten
# Neustart des Displays (wie audio und pegel)

%files
%license LICENSE
%doc README.md
%{_datadir}/saga-raum
%{_libexecdir}/saga-raum
%{_unitdir}/saga-raum.service
%{_unitdir}/saga-raum-kiosk.service
%{_userunitdir}/saga-raum-audio.service
%{_userunitdir}/saga-raum-pegel.service
%{_userunitdir}/saga-raum-licht.service
%{_sysusersdir}/saga-raum.conf
%dir %{_sysconfdir}/saga-raum
%config(noreplace) %{_sysconfdir}/saga-raum/raum.toml

%changelog
* Wed Dec 02 2026 Saga-Projekt <342035222+yggdrasil-sh@users.noreply.github.com> - 2.5.1-1
- Sprachkette: Audio-Helfer (User-Dienst), Steuerung des Sprach-Rechners, Antworten von Saga, Timer, Rueckgaengig
* Wed Dec 02 2026 Saga-Projekt <342035222+yggdrasil-sh@users.noreply.github.com> - 2.5.0-1
- Erste Version: Kopplung per QR mit Vergleichssymbolen, Ruhezustand, Bildschirmtastatur
