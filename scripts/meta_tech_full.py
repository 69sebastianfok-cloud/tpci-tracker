"""Full tech-card scan (prints only). Last 14 days of online Standard events with >= 32 players.

Like meta_tech.py, but instead of a fixed card list it tests EVERY card that looks like a choice
(in 2-50% of all lists and in >= 10% of lists of at least 2 archetypes with 30+ lists), and prints
every result, not just the top ones.

Output lines are tab-separated so they can be parsed:
  USAGE  card  share%  lists  top archetypes (deck:pct;...)
  CTRL   target  opponent  card  with%  n_with  without%  n_without  diff  z
         (target's win rate vs that opponent archetype when the OPPONENT's list has the card vs not; min 15 games a side)
  POOL   target  card  effect  weight  se  z  matchups
         (weighted average of CTRL rows with >= 25 games a side; weight = sum of min(n_with, n_without))
  OWN    deck  card  with%  n_with  without%  n_without  diff  z
         (the deck's overall win rate when ITS OWN list has the card vs not; min 40 games a side; NOT matchup-controlled)
Every card in data/tech_cards.json "tech" is always tested, even outside the candidate filters.
z = diff / standard error (|z| >= 2 is unlikely to be noise; |z| < 1.5 is mostly noise).
"""
import collections
import json
from pathlib import Path
import datetime as dt
import math
import time

import requests

API = "https://play.limitlesstcg.com/api"
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker tech scan)"}
DAYS, MIN_PLAYERS = 14, 32
BASIC_ENERGY = {f"{t} Energy" for t in ("Grass", "Fire", "Water", "Lightning", "Psychic", "Fighting", "Darkness", "Metal")}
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


def names(dl):
    return frozenset(c["name"] for sec in ("pokemon", "trainer", "energy") for c in (dl.get(sec) or []))


events, page = [], 1
while page <= 8:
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

games = []  # (my_deck, my_cards, opp_deck, opp_cards, result 0=win 1=loss 2=tie)
lists, deck_lists, card_lists = 0, collections.Counter(), collections.Counter()
by_deck = collections.defaultdict(collections.Counter)
read = 0
for t in events:
    try:
        st = api(f"/tournaments/{t['id']}/standings")
        pr = api(f"/tournaments/{t['id']}/pairings")
    except Exception as e:  # noqa: BLE001
        print("skip", t["id"], e)
        continue
    read += 1
    info = {}
    for e in st:
        d = deck(e)
        cs = names(e["decklist"]) if e.get("decklist") else None
        info[e.get("player")] = (d, cs)
        if cs is not None:
            lists += 1
            deck_lists[d] += 1
            for c in cs:
                card_lists[c] += 1
                by_deck[c][d] += 1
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
        for me, opp, r in ((info[a], info[b], ra), (info[b], info[a], rb)):
            if me[0] != opp[0] and opp[1] is not None:
                games.append((me[0], me[1], opp[0], opp[1], r))
    time.sleep(1.2)

big = {d for d, n in deck_lists.items() if n >= 30 and d not in ("Other", "Unknown")}
cands = []
for c, n in card_lists.items():
    share = n / max(1, lists)
    if c in BASIC_ENERGY or not (0.02 <= share <= 0.50):
        continue
    spread = [d for d in big if by_deck[c][d] / deck_lists[d] >= 0.10]
    if len(spread) >= 2:
        cands.append(c)
cands.sort(key=lambda c: -card_lists[c])
tf = Path("data/tech_cards.json")
listed = json.loads(tf.read_text(encoding="utf-8"))["tech"] if tf.exists() else []
for c in listed:
    if c in card_lists and c not in cands:
        cands.append(c)
cset = set(cands)

ctl = collections.defaultdict(lambda: [[0, 0, 0], [0, 0, 0]])
own = collections.defaultdict(lambda: [[0, 0, 0], [0, 0, 0]])
for me, mc, od, oc, r in games:
    for c in cset:
        ctl[(me, od, c)][0 if c in oc else 1][r] += 1
        if mc is not None:
            own[(me, c)][0 if c in mc else 1][r] += 1


def wr(x):
    n = sum(x)
    return ((x[0] + x[2] / 3) / n * 100, n) if n else (0.0, 0)


print(f"{read} of {len(events)} events read, {lists} decklists, {len(games)} game-sides, {len(cands)} candidate tech cards")
print("\n== USAGE ==")
for c in cands:
    tops = ";".join(f"{d}:{by_deck[c][d] / deck_lists[d] * 100:.0f}" for d, _ in by_deck[c].most_common(8) if d in big)
    print(f"USAGE\t{c}\t{card_lists[c] / lists * 100:.1f}\t{card_lists[c]}\t{tops}")

print("\n== CTRL ==")
pool = collections.defaultdict(lambda: [0.0, 0, 0.0, 0])
for (d, o, c), (wi, wo) in sorted(ctl.items()):
    p1, n1 = wr(wi)
    p0, n0 = wr(wo)
    if n1 >= 15 and n0 >= 15 and d in big:
        diff = p1 - p0
        se = 50 * math.sqrt(1 / n1 + 1 / n0)
        print(f"CTRL\t{d}\t{o}\t{c}\t{p1:.1f}\t{n1}\t{p0:.1f}\t{n0}\t{diff:+.1f}\t{diff / se:+.2f}")
        if n1 >= 25 and n0 >= 25:
            w = min(n1, n0)
            pool[(d, c)][0] += diff * w
            pool[(d, c)][1] += w
            pool[(d, c)][2] += (w * se) ** 2
            pool[(d, c)][3] += 1

print("\n== POOL ==")
for (d, c), (s, w, v, k) in sorted(pool.items(), key=lambda kv: kv[1][0] / kv[1][1]):
    eff = s / w
    se = math.sqrt(v) / w
    print(f"POOL\t{d}\t{c}\t{eff:+.1f}\t{w}\t{se:.1f}\t{eff / se:+.2f}\t{k}")

print("\n== OWN ==")
for (d, c), (wi, wo) in sorted(own.items()):
    p1, n1 = wr(wi)
    p0, n0 = wr(wo)
    if n1 >= 40 and n0 >= 40 and d in big:
        diff = p1 - p0
        se = 50 * math.sqrt(1 / n1 + 1 / n0)
        print(f"OWN\t{d}\t{c}\t{p1:.1f}\t{n1}\t{p0:.1f}\t{n0}\t{diff:+.1f}\t{diff / se:+.2f}")
