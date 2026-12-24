"""Deeper meta dive (prints only).

Online Standard events with >= 32 players over the last 21 days, in three weekly buckets.
  A. Weekly field share and match win rate per archetype (from pairings).
  B. Head-to-head win rates between the top archetypes (last 14 days).
  C. Field-wide tech card adoption by week (share of all decklists).
  D. Per-archetype list changes (all lists, week 1 vs weeks 2-3) and what top-8 lists do differently.
"""
import collections
import datetime as dt
import time

import requests

API = "https://play.limitlesstcg.com/api"
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker meta deep dive)"}
DAYS, MIN_PLAYERS = 21, 32
now = dt.datetime.now(dt.timezone.utc)
WATCH = ["Unfair Stamp", "Special Red Card", "Judge", "Crushing Hammer", "Enhanced Hammer", "Secret Box",
         "Gravity Mountain", "Jamming Tower", "Team Rocket's Watchtower", "Area Zero Underdepths", "Battle Cage",
         "Forest of Vitality", "Academy at Night", "Lucky Helmet", "Air Balloon", "Hero's Cape", "Boss's Orders",
         "Prime Catcher", "Night Stretcher", "Meowth ex", "Fezandipiti ex", "Lillie's Clefairy ex", "Munkidori",
         "Budew", "Shaymin", "Genesect", "Ciphermaniac's Codebreaking", "Dawn", "Cyrano", "Wally's Compassion",
         "Team Rocket's Petrel", "Rosa's Encouragement", "Switch", "Scoop Up Cyclone", "Tera Orb", "Poké Pad"]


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


def cards(dl):
    out = {}
    for sec in ("pokemon", "trainer", "energy"):
        for c in dl.get(sec, []) or []:
            out[c["name"]] = out.get(c["name"], 0) + int(c.get("count", 0))
    return out


def main():
    events, page = [], 1
    while page <= 10:
        batch = api("/tournaments", game="PTCG", format="STANDARD", limit=100, page=page)
        if not batch:
            break
        for t in batch:
            w = dt.datetime.fromisoformat(str(t["date"]).replace("Z", "+00:00"))
            if now - w <= dt.timedelta(days=DAYS) and t.get("players", 0) >= MIN_PLAYERS:
                t["wk"] = min(2, int((now - w).days // 7))
                events.append(t)
        if now - dt.datetime.fromisoformat(str(batch[-1]["date"]).replace("Z", "+00:00")) > dt.timedelta(days=DAYS):
            break
        page += 1
    print(f"{len(events)} events; by week (0=last 7 days): {collections.Counter(t['wk'] for t in events)}")

    share = [collections.Counter() for _ in range(3)]
    entries = [0, 0, 0]
    rec = [collections.defaultdict(lambda: [0, 0, 0]) for _ in range(3)]     # deck -> W L T
    h2h = collections.defaultdict(lambda: [0, 0, 0])                         # (a,b) -> W L T for a, weeks 0-1
    lists = [collections.defaultdict(list) for _ in range(3)]                 # deck -> [(cards, top8)]
    allists = [[] for _ in range(3)]
    ok = 0
    for t in events:
        wk = t["wk"]
        try:
            st = api(f"/tournaments/{t['id']}/standings")
            pr = api(f"/tournaments/{t['id']}/pairings")
        except Exception as e:  # noqa: BLE001
            print("skip", t["id"], e)
            continue
        ok += 1
        who = {}
        for e in st:
            name = deck(e)
            who[e.get("player")] = name
            share[wk][name] += 1
            entries[wk] += 1
            if e.get("decklist"):
                c = cards(e["decklist"])
                lists[wk][name].append((c, (e.get("placing") or 999) <= 8))
                allists[wk].append(c)
        for m in pr:
            a, b, w = m.get("player1"), m.get("player2"), m.get("winner")
            if not a or not b:
                continue
            da, db = who.get(a, "Unknown"), who.get(b, "Unknown")
            if w == a:
                res = (0, 1)
            elif w == b:
                res = (1, 0)
            elif str(w) == "0":
                res = (2, 2)
            else:
                continue
            for x, y, r in ((da, db, res[0]), (db, da, res[1])):
                rec[wk][x][r] += 1
                if wk <= 1 and x != y:
                    h2h[(x, y)][r] += 1
        time.sleep(1.2)
    print(f"read {ok} events")

    def wr(wlt):
        w, l, t = wlt
        n = w + l + t
        return (w + t / 3) / n * 100 if n else 0, n

    top = [d for d, _ in (share[0] + share[1]).most_common(16) if d not in ("Unknown", "Other")]
    print("\n== A. WEEKLY FIELD SHARE % and MATCH WIN RATE % (wk0 = last 7 days, wk2 = 15-21 days ago) ==")
    for d in top:
        s = " | ".join(f"wk{w}: {share[w][d] / entries[w] * 100 if entries[w] else 0:4.1f}% "
                       f"WR {wr(rec[w][d])[0]:4.1f} (n={wr(rec[w][d])[1]})" for w in (2, 1, 0))
        print(f"  {d[:28]:28} {s}")

    print("\n== B. HEAD TO HEAD, last 14 days (row deck's win rate vs column deck, games) ==")
    for a in top[:14]:
        row = []
        for b in top[:14]:
            if a == b:
                continue
            p, n = wr(h2h[(a, b)])
            if n >= 15:
                row.append(f"{b[:16]} {p:.0f}%({n})")
        print(f"  {a[:24]:24} -> " + ", ".join(row))

    print("\n== C. FIELD-WIDE CARD ADOPTION (% of all decklists playing it) ==")
    for c in WATCH:
        v = [sum(1 for l in allists[w] if c in l) / len(allists[w]) * 100 if allists[w] else 0 for w in (2, 1, 0)]
        print(f"  {c[:28]:28} wk2 {v[0]:5.1f}%  wk1 {v[1]:5.1f}%  wk0 {v[2]:5.1f}%  change {v[2] - v[0]:+5.1f}")
    # biggest movers among all cards in >= 3% of lists
    pool = collections.Counter()
    for w in range(3):
        for l in allists[w]:
            pool.update(l.keys())
    movers = []
    for c, n in pool.items():
        if n < 0.03 * sum(len(a) for a in allists):
            continue
        a0 = sum(1 for l in allists[0] if c in l) / max(1, len(allists[0])) * 100
        a2 = sum(1 for l in allists[2] if c in l) / max(1, len(allists[2])) * 100
        movers.append((a0 - a2, c, a2, a0))
    movers.sort()
    print("  biggest risers:", ", ".join(f"{c} {a:.0f}→{b:.0f}%" for d, c, a, b in movers[-15:][::-1]))
    print("  biggest fallers:", ", ".join(f"{c} {a:.0f}→{b:.0f}%" for d, c, a, b in movers[:15]))

    print("\n== D. LIST CHANGES PER DECK (all lists: wk0 vs wk1-2) and TOP-8 vs REST (last 14 days) ==")
    for d in top[:12]:
        new = [c for c, _ in lists[0][d]]
        old = [c for w in (1, 2) for c, _ in lists[w][d]]
        if len(new) < 8 or len(old) < 8:
            continue

        def agg(ls):
            inc, cop = collections.Counter(), collections.Counter()
            for l in ls:
                for k, v in l.items():
                    inc[k] += 1
                    cop[k] += v
            return {k: (inc[k] / len(ls), cop[k] / inc[k]) for k in inc}
        A, B = agg(new), agg(old)
        ch = []
        for k in set(A) | set(B):
            x, y = A.get(k, (0, 0)), B.get(k, (0, 0))
            if abs(x[0] - y[0]) >= 0.12 or (x[0] > 0.6 and y[0] > 0.6 and abs(x[1] - y[1]) >= 0.4):
                ch.append((x[0] - y[0], k, y, x))
        ch.sort(reverse=True)
        print(f"\n-- {d}: {len(new)} lists wk0 vs {len(old)} earlier")
        print("   in:  " + "; ".join(f"{k} {y[0]*100:.0f}%→{x[0]*100:.0f}% (avg {x[1]:.1f})" for dd, k, y, x in ch if dd > 0)[:700])
        print("   out: " + "; ".join(f"{k} {y[0]*100:.0f}%→{x[0]*100:.0f}%" for dd, k, y, x in reversed(ch) if dd < 0)[:700])
        print("   count changes: " + "; ".join(f"{k} {y[1]:.1f}→{x[1]:.1f}" for dd, k, y, x in ch
                                            if x[0] > 0.6 and y[0] > 0.6 and abs(x[1] - y[1]) >= 0.4)[:400])
        t8 = [c for w in (0, 1) for c, top8 in lists[w][d] if top8]
        rest = [c for w in (0, 1) for c, top8 in lists[w][d] if not top8]
        if len(t8) >= 6 and len(rest) >= 10:
            T, R = agg(t8), agg(rest)
            diff = sorted(((T.get(k, (0, 0))[0] - R.get(k, (0, 0))[0], k) for k in set(T) | set(R)), reverse=True)
            print(f"   top-8 lists ({len(t8)}) play MORE: " + ", ".join(f"{k} {T.get(k,(0,0))[0]*100:.0f}% vs {R.get(k,(0,0))[0]*100:.0f}%" for v, k in diff[:6] if v >= 0.12))
            print(f"   top-8 lists play LESS: " + ", ".join(f"{k} {T.get(k,(0,0))[0]*100:.0f}% vs {R.get(k,(0,0))[0]*100:.0f}%" for v, k in diff[::-1][:6] if v <= -0.12))


if __name__ == "__main__":
    main()
