#!/bin/zsh
# Bugs-DB 2274 K-F: UI-Test Diktat (bis zum Knopf/Hinweis, ohne Server und ohne Mikrofon). In ios/, Projekt mit xcodegen
# erzeugt, eigener (Wegwerf-)Simulator gebootet:  Tests/Dictation/run.sh <sim-id> <derived-data>
set -u
SIM=$1 DD=$2
LOG=$(mktemp -t dictui)
xcodebuild test -project Hlidskjalf.xcodeproj -scheme DictationUITests -configuration Debug -destination "id=$SIM" \
  -derivedDataPath $DD CODE_SIGNING_ALLOWED=NO > $LOG 2>&1
RC=$?
grep -E "Test Case .*(passed|failed)|error:|Executed" $LOG | tail -12
echo "rc=$RC log=$LOG"
