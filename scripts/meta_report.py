"""Meta snapshot for the international (TPCi) Standard format. Prints only; posts nothing.

1. Limitless Online: Standard events with >= MIN_PLAYERS in the last DAYS days, split into
   the last 7 days ("recent") vs the days before ("earlier"). Field share, top-8 share,
   wins, and conversion per archetype.
2. Majors on limitlesstcg.com: the latest in-person events, deck counts in top 16 and winner.
3. List changes: for the top archetypes, card inclusion/average copies in top-8 online lists,
   recent vs earlier.
"""
import collections
import datetime as dt
import html as htmllib
import json
import re
import time

import requests

API = "https://play.limitlesstcg.com/api"
SITE = "https://limitlesstcg.com"
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker meta report)"}
DAYS = 21
MIN_PLAYERS = 32
now = dt.datetime.now(dt.timezone.utc)


def api(path, **p):
    for _ in range(3):
        r = requests.get(f"{API}{path}", params=p or None, headers=UA, timeout=60)
        if r.status_code == 429:
            time.sleep(5)
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()


def deck(e):
    d = e.get("deck")
    return (d.get("name") if isinstance(d, dict) else d) or "Unknown"


def online():
    events, page = [], 1
    while page <= 10:
        batch = api("/tournaments", game="PTCG", format="STANDARD", limit=100, page=page)
        if not batch:
            break
        for t in batch:
            when = dt.datetime.fromisoformat(str(t["date"]).replace("Z", "+00:00"))
            if now - when <= dt.timedelta(days=DAYS) and t.get("players", 0) >= MIN_PLAYERS:
                t["_when"] = when
                events.append(t)
        last = dt.datetime.fromisoformat(str(batch[-1]["date"]).replace("Z", "+00:00"))
        if now - last > dt.timedelta(days=DAYS):
            break
        page += 1
    print(f"ONLINE: {len(events)} Standard events >= {MIN_PLAYERS} players in last {DAYS} days")
    stats = {k: collections.defaultdict(lambda: [0, 0, 0]) for k in ("recent", "earlier")}
    lists = {k: collections.defaultdict(list) for k in ("recent", "earlier")}
    totals = {"recent": [0, 0, 0], "earlier": [0, 0, 0]}
    for t in events:
        per = "recent" if now - t["_when"] <= dt.timedelta(days=7) else "earlier"
        try:
            st = api(f"/tournaments/{t['id']}/standings")
        except Exception as e:  # noqa: BLE001
            print("  skip", t["id"], e)
            continue
        totals[per][2] += 1
        for e in st:
            name = deck(e)
            place = e.get("placing") or 9999
            s = stats[per][name]
            s[0] += 1
            totals[per][0] += 1
            if place <= 8:
                s[1] += 1
                totals[per][1] += 1
                if e.get("decklist"):
                    lists[per][name].append(e["decklist"])
            if place == 1:
                s[2] += 1
        time.sleep(0.3)
    for per in ("recent", "earlier"):
        n, top, ev = totals[per]
        print(f"\n== {per.upper()} ({'last 7 days' if per == 'recent' else f'8-{DAYS} days ago'}): "
              f"{ev} events, {n} entries, {top} top-8 spots")
        rows = sorted(stats[per].items(), key=lambda kv: -kv[1][1])[:22]
        for name, (cnt, t8, w) in rows:
            fs, ts = cnt / n * 100 if n else 0, t8 / top * 100 if top else 0
            print(f"  {name[:34]:34} field {fs:5.1f}%  top8 {ts:5.1f}%  wins {w:3}  conv {ts / fs if fs else 0:4.2f}")
    return stats, totals, lists


def card_changes(lists, stats, totals):
    print("\n== LIST CHANGES in top-8 online lists (recent vs earlier) ==")
    top = sorted(stats["recent"].items(), key=lambda kv: -kv[1][1])[:8]
    for name, _ in top:
        a, b = lists["recent"].get(name, []), lists["earlier"].get(name, [])
        if len(a) < 3:
            continue

        def agg(ls):
            inc, cop = collections.Counter(), collections.Counter()
            for dl in ls:
                seen = {}
                for sec in ("pokemon", "trainer", "energy"):
                    for c in dl.get(sec, []) or []:
                        seen[c["name"]] = seen.get(c["name"], 0) + int(c.get("count", 0))
                for k, v in seen.items():
                    inc[k] += 1
                    cop[k] += v
            return {k: (inc[k] / len(ls), cop[k] / inc[k]) for k in inc}
        ra, rb = agg(a), agg(b) if b else {}
        print(f"\n-- {name}: {len(a)} recent top-8 lists, {len(b)} earlier")
        core = sorted(((k, v) for k, v in ra.items() if v[0] >= 0.9), key=lambda kv: -kv[1][1])
        print("   core (>=90%):", ", ".join(f"{v[1]:.1f} {k}" for k, v in core[:22]))
        flex = sorted(((k, v) for k, v in ra.items() if 0.25 <= v[0] < 0.9), key=lambda kv: -kv[1][0])
        print("   flex (25-90%):", ", ".join(f"{k} {v[0]*100:.0f}%x{v[1]:.1f}" for k, v in flex[:18]))
        if rb:
            moves = []
            for k in set(ra) | set(rb):
                x, y = ra.get(k, (0, 0)), rb.get(k, (0, 0))
                d = x[0] - y[0]
                if abs(d) >= 0.2:
                    moves.append((d, k, x[0], y[0]))
            moves.sort(reverse=True)
            print("   rising:", ", ".join(f"{k} {y*100:.0f}%→{x*100:.0f}%" for d, k, x, y in moves if d > 0)[:600])
            print("   falling:", ", ".join(f"{k} {y*100:.0f}%→{x*100:.0f}%" for d, k, x, y in reversed(moves) if d < 0)[:600])


def majors():
    print("\n== MAJORS (limitlesstcg.com) ==")
    h = requests.get(f"{SITE}/tournaments", params={"game": "POKEMON"}, headers=UA, timeout=60).text
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", h, re.S)
    done = 0
    for row in rows:
        link = re.search(r'href="/tournaments/(\d+)"', row)
        if not link:
            continue
        label = htmllib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", row))).strip()
        tid = link.group(1)
        p = requests.get(f"{SITE}/tournaments/{tid}", headers=UA, timeout=60).text
        title = htmllib.unescape((re.search(r"<title>(.*?)</title>", p, re.S) or [None, "?"])[1]).replace(" – Limitless", "").replace(" | Limitless", "")
        ranks = re.findall(r'<tr[^>]*data-rank="(\d+)"[^>]*>', p)
        decks = []
        for tr in re.findall(r"<tr[^>]*data-rank=\"\d+\"[^>]*>", p):
            a = dict(re.findall(r'data-([a-z-]+)="([^"]*)"', tr))
            decks.append((int(a.get("rank", 9999)), htmllib.unescape(a.get("deck", "?"))))
        if not decks:
            print(f"  {label[:120]}  (no standings parsed)")
        else:
            decks.sort()
            t16 = collections.Counter(d for r, d in decks if r <= 16)
            allc = collections.Counter(d for r, d in decks)
            print(f"\n  {title} | {label[:90]}")
            print(f"    winner: {decks[0][1]} | top 8: {', '.join(d for r, d in decks if r <= 8)}")
            print(f"    top16 counts: {dict(t16.most_common(10))}")
            print(f"    day-1 field top 12 (of {len(decks)} with decks): {dict(allc.most_common(12))}")
        done += 1
        if done >= 8:
            break


if __name__ == "__main__":
    s, tot, ls = online()
    card_changes(ls, s, tot)
    try:
        majors()
    except Exception as e:  # noqa: BLE001
        print("majors failed:", e)
