"""Full matchup table (prints only). Last 21 days of online Standard events with >= 32 players.

Every archetype pair, not just the top decks. Output lines are tab-separated:
  DECK  deck  lists  games  wins  losses  ties  win%           (overall, mirrors excluded)
  MU    deck  opponent  games  wins  losses  ties  win%  z    (deck's result vs that opponent; ties = 1/3 win)
Only pairs with >= 10 games are printed. z = (win% - 50) / standard error, so |z| >= 2 is unlikely to be luck.
"""
import collections
import datetime as dt
import math
import time

import requests

API = "https://play.limitlesstcg.com/api"
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker matchups)"}
DAYS, MIN_PLAYERS, MIN_GAMES = 21, 32, 10
now = dt.datetime.now(dt.timezone.utc)


def api(path, **p):
    for i in range(6):
        r = requests.get(f"{API}{path}", params=p or None, headers=UA, timeout=60)
        if r.status_code == 429:
            time.sleep(10 * (i + 1))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()


def deck(e):
    d = e.get("deck")
    return (d.get("name") if isinstance(d, dict) else d) or "Unknown"


events, page = [], 1
while page <= 10:
    batch = api("/tournaments", game="PTCG", format="STANDARD", limit=100, page=page)
    if not batch:
        break
    for t in batch:
        w = dt.datetime.fromisoformat(str(t["date"]).replace("Z", "+00:00"))
        if now - w <= dt.timedelta(days=DAYS) and t.get("players", 0) >= MIN_PLAYERS:
            events.append(t)
    if now - dt.datetime.fromisoformat(str(batch[-1]["date"]).replace("Z", "+00:00")) > dt.timedelta(days=DAYS):
        break
    page += 1

mu = collections.defaultdict(lambda: [0, 0, 0])
tot = collections.defaultdict(lambda: [0, 0, 0])
lists = collections.Counter()
read = 0
for t in events:
    try:
        st = api(f"/tournaments/{t['id']}/standings")
        pr = api(f"/tournaments/{t['id']}/pairings")
    except Exception as e:  # noqa: BLE001
        print("skip", t["id"], e)
        continue
    read += 1
    info = {e.get("player"): deck(e) for e in st}
    for d in info.values():
        lists[d] += 1
    for m in pr:
        a, b, w = m.get("player1"), m.get("player2"), m.get("winner")
        if not a or not b or a not in info or b not in info:
            continue
        if w == a:
            ra, rb = 0, 1
        elif w == b:
            ra, rb = 1, 0
        elif str(w) == "0":
            ra = rb = 2
        else:
            continue
        da, db = info[a], info[b]
        if da == db:
            continue
        mu[(da, db)][ra] += 1
        mu[(db, da)][rb] += 1
        tot[da][ra] += 1
        tot[db][rb] += 1
    time.sleep(1.2)


def wr(x):
    n = sum(x)
    return ((x[0] + x[2] / 3) / n * 100, n) if n else (0.0, 0)


print(f"{read} of {len(events)} events read (last {DAYS} days, {MIN_PLAYERS}+ players)")
print("\n== DECK ==")
for d, x in sorted(tot.items(), key=lambda kv: -sum(kv[1])):
    p, n = wr(x)
    print(f"DECK\t{d}\t{lists[d]}\t{n}\t{x[0]}\t{x[1]}\t{x[2]}\t{p:.1f}")
print("\n== MU ==")
for (d, o), x in sorted(mu.items()):
    p, n = wr(x)
    if n >= MIN_GAMES:
        z = (p - 50) / (50 / math.sqrt(n))
        print(f"MU\t{d}\t{o}\t{n}\t{x[0]}\t{x[1]}\t{x[2]}\t{p:.1f}\t{z:+.2f}")
