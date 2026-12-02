# Sprach-Rechner des Raumdisplays: Bibliotheken (Wheels fuer python3.13, gepinnt mit SHA-256 in
# rechner-requirements.txt), systemd-Units und Benutzer. Der Code liegt im Paket saga-raum (saga_raum/rechner.py).
%global debug_package %{nil}
%global __os_install_post %{nil}
%global _build_id_links none
%global site %{_libdir}/saga-raum-rechner/site-packages

Name:           saga-raum-rechner
Version:        %{raum_version}
Release:        %{raum_release}%{?dist}
Summary:        Saga room display speech worker (wake word, Whisper, Piper) without network
Summary(de):    Saga-Raumdisplay: Sprach-Rechner (Wake Word, Whisper, Piper) ohne Netz
License:        AGPL-3.0-only AND MIT AND Apache-2.0 AND BSD-3-Clause AND GPL-3.0-or-later
URL:            https://github.com/yggdrasil-sh/saga-apps
Source0:        %{name}-wheels-%{version}.tar
Source1:        %{name}-data-%{version}.tar.gz
ExclusiveArch:  x86_64
BuildRequires:  python3.13
BuildRequires:  systemd-rpm-macros
Requires:       python3.13
Requires:       saga-raum >= 2.5.1
# Vendorte Wheels bringen ihre Bibliotheken mit (*.libs); keine automatischen Abhaengigkeiten daraus ableiten
AutoReqProv:    no
Requires:       glibc
Requires:       libstdc++

%description
Speech worker of the Saga room display: wake word (openWakeWord models via
onnxruntime), end-of-utterance detection, speech recognition (faster-whisper)
and speech output (Piper). Runs as its own user without network; audio and
recognised text stay in memory.

%prep
%setup -q -c -n %{name}-%{version} -a 1

%build

%install
python3.13 -m venv %{_builddir}/bauvenv
%{_builddir}/bauvenv/bin/python -m pip install -q --no-index --no-deps --no-compile --only-binary :all: --require-hashes \
    --find-links wheels --target %{buildroot}%{site} -r data/rechner-requirements.txt
rm -rf %{buildroot}%{site}/bin
python3.13 -m compileall -q -j0 -d %{site} %{buildroot}%{site} || :
install -Dm755 data/saga-raum-rechner %{buildroot}%{_libexecdir}/saga-raum/saga-raum-rechner
install -Dm644 data/saga-raum-rechner.service %{buildroot}%{_unitdir}/saga-raum-rechner.service
install -Dm644 data/saga-raum-rechner-audio.socket %{buildroot}%{_unitdir}/saga-raum-rechner-audio.socket
install -Dm644 data/saga-raum-rechner-steuer.socket %{buildroot}%{_unitdir}/saga-raum-rechner-steuer.socket
install -Dm644 data/saga-raum-rechner.sysusers %{buildroot}%{_sysusersdir}/saga-raum-rechner.conf

%check
PYTHONPATH=%{buildroot}%{site} python3.13 -sB -c "import numpy, onnxruntime, ctranslate2, tokenizers, piper; print('ok')"

%post
%systemd_post saga-raum-rechner-audio.socket saga-raum-rechner-steuer.socket saga-raum-rechner.service

%preun
%systemd_preun saga-raum-rechner-audio.socket saga-raum-rechner-steuer.socket saga-raum-rechner.service

%postun
%systemd_postun_with_restart saga-raum-rechner.service

%files
%{_libdir}/saga-raum-rechner
%{_libexecdir}/saga-raum/saga-raum-rechner
%{_unitdir}/saga-raum-rechner.service
%{_unitdir}/saga-raum-rechner-audio.socket
%{_unitdir}/saga-raum-rechner-steuer.socket
%{_sysusersdir}/saga-raum-rechner.conf

%changelog
* Wed Dec 02 2026 Saga-Projekt <342035222+yggdrasil-sh@users.noreply.github.com> - 2.5.1-1
- Erste Version: Wake Word, Whisper base, Piper; eigener Benutzer, kein Netz, Socket-Aktivierung
