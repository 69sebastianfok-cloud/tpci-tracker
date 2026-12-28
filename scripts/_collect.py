import datetime as dt, json, os, sys, time
sys.path.insert(0, "scripts")
from pokekameshi import read_day
os.makedirs("out", exist_ok=True); out = {}
d = dt.date(2026, 12, 1)
while d <= dt.date(2026, 12, 28):
    try:
        w, p, pr = read_day(d.isoformat()); print(d, None if w is None else len(w), p, pr, flush=True)
        if w: out[d.isoformat()] = w
    except Exception as e: print(d, "ERR", e, flush=True)
    d += dt.timedelta(1); time.sleep(1.5)
for k, v in out.items():
    for w in v: print("ROW", json.dumps([k, w], ensure_ascii=False), flush=True)
