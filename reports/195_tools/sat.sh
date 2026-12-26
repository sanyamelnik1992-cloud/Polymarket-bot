#!/usr/bin/env bash
# sweeps of the games that started between $1 and $2 (UTC, ISO), trades of the days $3 .. $4; results in sat/$5
set -e
T=/home/user/Polymarket-bot/reports/193_tools; export PYTHONPATH=$T:/home/user/Polymarket-bot/reports/191_tools:/home/user/Polymarket-bot/reports/195_tools
d=sat/$5; rm -rf $d; mkdir -p $d/p
python $(dirname "$0")/today_ev.py $1 $2 $d/ev.json
python $T/orders2.py $d/ev.json $d $3 $4 10 game | tail -1
ln -sfn ../ev.json $d/p/events.json; ln -sfn ../orders $d/p/orders
python $T/gsim.py $d/p $d/gb.pkl $3 $4 | tail -1
