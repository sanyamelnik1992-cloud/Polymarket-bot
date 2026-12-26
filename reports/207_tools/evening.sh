#!/usr/bin/env bash
# everything for the evening message: bash evening.sh [cheap mid top start times]
cd /tmp/claude-0/s/591621585521/scratchpad/night/cheap
T1=$(date -u -d '-10 min' +%Y-%m-%dT%H:%M:00Z); ND=$(date -u -d '+1 day' +%Y-%m-%d)
(cd ../../own && timeout 100 python own.py $(date -u -d '2026-12-26 06:00' +%s) > own.out 2>&1) &
bash sat.sh 2026-12-25T20:00:00Z $T1 2026-12-26 $ND day > sat.out 2>&1; wait
echo "== falls and our purchases"; timeout 110 python catch.py day ${1:-06:46} ${2:-07:05} ${3:-09:27} | cut -c1-220
echo "== our own trades"; tail -n +3 ../../own/own.out | cut -c1-140
