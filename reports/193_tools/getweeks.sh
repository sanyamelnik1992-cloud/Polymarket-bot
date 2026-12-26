# name, first day (events that end), day after the last, trades from, trades to
get() { python ev_games.py $2 $3 games/$1.json > games/ev_$1.log 2>&1 && python orders2.py games/$1.json games/$1 $4 $5 200 game > games/$1.log 2>&1 && mkdir -p games/p_$1 && ln -sfn ../$1.json games/p_$1/events.json && ln -sfn ../$1/orders games/p_$1/orders && python gsim.py games/p_$1 games/g_$1.pkl $4 $5 > games/sim_$1.log 2>&1; }
for x in "$@"; do set -- $x; get $1 $2 $3 $4 $5; done
