#!/bin/zsh
# Bugs-DB 2665: UI-Test Checkliste abhaken (ohne Server). In ios/, Projekt mit xcodegen
# erzeugt, eigener (Wegwerf-)Simulator gebootet:  Tests/Checklist/run.sh <sim-id> <derived-data>
set -u
SIM=$1 DD=$2
LOG=$(mktemp -t checkui)
xcodebuild test -project Hlidskjalf.xcodeproj -scheme ChecklistUITests -configuration Debug -destination "id=$SIM" \
  -derivedDataPath $DD CODE_SIGNING_ALLOWED=NO > $LOG 2>&1
RC=$?
grep -E "Test Case .*(passed|failed)|error:|Executed" $LOG | tail -12
echo "rc=$RC log=$LOG"
