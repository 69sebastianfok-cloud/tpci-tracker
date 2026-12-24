"""Tech card impact (prints only). Last 14 days of online Standard events with >= 32 players.

For each tech card: share of all lists, which archetypes play it, and its effect on target matchups:
win rate of TARGET archetypes against opponents whose list has the card vs opponents without it.
"""
import collections
import datetime as dt
import time

import requests

API = "https://play.limitlesstcg.com/api"
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker tech report)"}
DAYS, MIN_PLAYERS = 14, 32
now = dt.datetime.now(dt.timezone.utc)
TECH = ["Shaymin", "Psyduck", "Genesect", "Genesect ex", "Lillie's Clefairy ex", "Budew", "Munkidori", "Toucannon",
        "Pawmot", "Mew ex", "Dudunsparce ex", "Tapu Bulu", "Tapu Koko ex", "Moltres", "Chien-Pao", "Spiritomb",
        "Regigigas", "Kyurem", "Yveltal", "Passimian", "Celebi", "Iron Thorns ex", "Bloodmoon Ursaluna ex",
        "Enhanced Hammer", "Crushing Hammer", "Jamming Tower", "Gravity Mountain", "Team Rocket's Watchtower",
        "Unfair Stamp", "Special Red Card", "Judge", "Lucky Helmet", "Hero's Cape", "Air Balloon"]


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
    return {c["name"] for sec in ("pokemon", "trainer", "energy") for c in (dl.get(sec) or [])}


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

lists, by_deck = 0, collections.defaultdict(collections.Counter)
deck_lists = collections.Counter()
card_lists = collections.Counter()
# matchup effect: (target_deck, card) -> [W,L,T] vs opponents WITH card, and WITHOUT
eff = collections.defaultdict(lambda: [[0, 0, 0], [0, 0, 0]])
# controlled: (target, opp_archetype, card) -> [with, without]
ctl = collections.defaultdict(lambda: [[0, 0, 0], [0, 0, 0]])
# also: decks playing the card vs everyone (with vs without within the same archetype)
own = collections.defaultdict(lambda: [[0, 0, 0], [0, 0, 0]])
for t in events:
    try:
        st = api(f"/tournaments/{t['id']}/standings")
        pr = api(f"/tournaments/{t['id']}/pairings")
    except Exception as e:  # noqa: BLE001
        print("skip", t["id"], e)
        continue
    info = {}
    for e in st:
        d = deck(e)
        cs = names(e["decklist"]) if e.get("decklist") else None
        info[e.get("player")] = (d, cs)
        if cs is not None:
            lists += 1
            deck_lists[d] += 1
            for c in TECH:
                if c in cs:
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
        for (me, opp, r) in ((info[a], info[b], ra), (info[b], info[a], rb)):
            if me[0] == opp[0] or opp[1] is None:
                continue
            for c in TECH:
                eff[(me[0], c)][0 if c in opp[1] else 1][r] += 1
                ctl[(me[0], opp[0], c)][0 if c in opp[1] else 1][r] += 1
                if me[1] is not None:
                    own[(me[0], c)][0 if c in me[1] else 1][r] += 1
    time.sleep(1.2)


def wr(x):
    n = sum(x)
    return ((x[0] + x[2] / 3) / n * 100, n) if n else (0, 0)


print(f"{len(events)} events, {lists} decklists")
print("\n== TECH CARD USAGE (share of all lists; top archetypes playing it, % of that archetype's lists) ==")
for c in TECH:
    tops = ", ".join(f"{d} {n / deck_lists[d] * 100:.0f}%" for d, n in by_deck[c].most_common(5) if deck_lists[d] >= 30)
    print(f"  {c[:24]:24} {card_lists[c] / max(1, lists) * 100:5.1f}% | {tops}")

print("\n== MATCHUP IMPACT: target deck's win rate vs opponents WITH the card vs WITHOUT (min 40 games each) ==")
rows = []
for (d, c), (wi, wo) in eff.items():
    p1, n1 = wr(wi)
    p0, n0 = wr(wo)
    if n1 >= 40 and n0 >= 40 and deck_lists[d] >= 60:
        rows.append((p1 - p0, d, c, p1, n1, p0, n0))
rows.sort()
for r in rows[:40]:
    print(f"  {r[1][:26]:26} vs {r[2][:22]:22} with {r[3]:4.1f}% (n={r[4]})  without {r[5]:4.1f}% (n={r[6]})  diff {r[0]:+.1f}")
print("  -- cards that HELP the target (opponent having it is good for target):")
for r in rows[-10:][::-1]:
    print(f"  {r[1][:26]:26} vs {r[2][:22]:22} with {r[3]:4.1f}% (n={r[4]})  without {r[5]:4.1f}% (n={r[6]})  diff {r[0]:+.1f}")

print("\n== SAME DECK WITH vs WITHOUT the card (overall win rate, min 40 games each) ==")
rows = []
for (d, c), (wi, wo) in own.items():
    p1, n1 = wr(wi)
    p0, n0 = wr(wo)
    if n1 >= 40 and n0 >= 40:
        rows.append((p1 - p0, d, c, p1, n1, p0, n0))
rows.sort(reverse=True)
for r in rows[:25]:
    print(f"  {r[1][:26]:26} + {r[2][:22]:22} {r[3]:4.1f}% (n={r[4]}) vs without {r[5]:4.1f}% (n={r[6]})  diff {r[0]:+.1f}")


print("\n== CONTROLLED: target vs the SAME opponent archetype, opponent list WITH card vs WITHOUT (min 25 games each side) ==")
pooled = collections.defaultdict(lambda: [0.0, 0])
rows = []
for (d, o, c), (wi, wo) in ctl.items():
    p1, n1 = wr(wi)
    p0, n0 = wr(wo)
    if n1 >= 25 and n0 >= 25:
        rows.append((p1 - p0, d, o, c, p1, n1, p0, n0))
        w = min(n1, n0)
        pooled[(d, c)][0] += (p1 - p0) * w
        pooled[(d, c)][1] += w
rows.sort()
for r in rows[:30]:
    print(f"  {r[1][:22]:22} vs {r[2][:20]:20} with {r[3][:20]:20} {r[4]:4.1f}% (n={r[5]}) | without {r[6]:4.1f}% (n={r[7]}) | {r[0]:+.1f}")
print("  -- helps the target:")
for r in rows[-12:][::-1]:
    print(f"  {r[1][:22]:22} vs {r[2][:20]:20} with {r[3][:20]:20} {r[4]:4.1f}% (n={r[5]}) | without {r[6]:4.1f}% (n={r[7]}) | {r[0]:+.1f}")
print("\n== POOLED controlled effect of an opponent's tech card on a target deck (weighted, min 80 weight) ==")
pr_ = sorted(((v[0] / v[1], k, v[1]) for k, v in pooled.items() if v[1] >= 80))
for e, (d, c), w in pr_[:25]:
    print(f"  {d[:26]:26} hurt by opp {c[:22]:22} {e:+.1f} pts (weight {w})")
print("  -- helps:")
for e, (d, c), w in pr_[-8:][::-1]:
    print(f"  {d[:26]:26} vs opp {c[:22]:22} {e:+.1f} pts (weight {w})")
print("\n== SPECIFIC CHECKS ==")
for d, c in [("Slowking", "Shaymin"), ("Dragapult", "Shaymin"), ("Dragapult Blaziken", "Shaymin"), ("Talonflame Dusknoir", "Psyduck"),
             ("Dragapult Dusknoir", "Psyduck"), ("Dragapult", "Lillie's Clefairy ex"), ("Basic Box", "Budew"), ("Alakazam Dudunsparce", "Budew"),
             ("Mega Excadrill", "Genesect"), ("Basic Box", "Genesect"), ("Slowking", "Genesect"), ("Slowking", "Psyduck"), ("Dragapult", "Psyduck")]:
    wi, wo = eff[(d, c)]
    p1, n1 = wr(wi); p0, n0 = wr(wo)
    pc = pooled.get((d, c), [0, 0])
    print(f"  {d} vs opp with {c}: {p1:.1f}% (n={n1}) vs without {p0:.1f}% (n={n0}); controlled {pc[0]/pc[1] if pc[1] else 0:+.1f} (w={pc[1]})")
    for (dd, o, cc), (a, b) in ctl.items():
        if dd == d and cc == c:
            q1, m1 = wr(a); q0, m0 = wr(b)
            if m1 >= 10 and m0 >= 10:
                print(f"      vs {o}: with {q1:.0f}% (n={m1}) without {q0:.0f}% (n={m0})")
