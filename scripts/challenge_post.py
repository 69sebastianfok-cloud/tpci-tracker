"""Limitless online 'challenge' finder for the Pokemon group.

Finds upcoming Limitless Online (play.limitlesstcg.com) PTCG tournaments that:
  - are best-of-3,
  - have more than MIN_PLAYERS registered (or a cap above it, see below),
  - start at or after START_FROM (SGT) and are estimated to finish by END_BY (SGT).

DRY_RUN=1 (default) prints everything and sends nothing.
"""
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone

import requests

API = "https://play.limitlesstcg.com/api"
PLAY = "https://play.limitlesstcg.com"
SGT = timezone(timedelta(hours=8))

MIN_PLAYERS = int(os.environ.get("MIN_PLAYERS", "64"))
START_FROM_H = int(os.environ.get("START_FROM_H", "19"))   # 7pm SGT
END_BY_H = int(os.environ.get("END_BY_H", "24"))           # midnight SGT
ROUND_MIN_BO3 = int(os.environ.get("ROUND_MIN_BO3", "55"))  # minutes per BO3 round incl. turnaround
DEBUG = os.environ.get("DEBUG", "0") == "1"
TOKEN = os.environ.get("TPCI_BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("THREAD_ID", "63411")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN
STATE = "state/challenge.json"


def get(path, **params):
    r = requests.get(f"{API}{path}", params=params or None, timeout=60)
    r.raise_for_status()
    return r.json()


def parse_dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def upcoming():
    """Scrape the Upcoming tab (the API list only returns past events)."""
    import re
    html = requests.get(f"{PLAY}/tournaments/upcoming", params={"game": "PTCG"}, timeout=60,
                        headers={"User-Agent": "Mozilla/5.0"}).text
    if DEBUG:
        i = html.find("/tournament/")
        print("RAW HTML ROW", html[max(0, i - 900):i + 900].replace("\n", " "))
    out, seen = [], set()
    for row in re.findall(r"<tr[^>]*>.*?</tr>", html, flags=re.S):
        m = re.search(r"/tournament/([0-9a-f]{24})/", row)
        if not m or m.group(1) in seen:
            continue
        tid = m.group(1)
        seen.add(tid)
        name = re.sub(r"<[^>]+>", "", (re.search(r'/details"[^>]*>(.*?)</a>', row, re.S) or m).group(1)).strip()
        reg = re.search(r"(\d+)\s*(?:/\s*(\d+))?\s*Registration", re.sub(r"<[^>]+>", " ", row))
        attrs = dict(re.findall(r'data-([a-z-]+)="([^"]*)"', row))
        out.append({"id": tid, "name": name, "players": int(reg.group(1)) if reg else 0,
                    "cap": int(reg.group(2)) if reg and reg.group(2) else None,
                    "open": "/register" in row, "attrs": attrs})
    return out


def phases_info(d):
    phases = d.get("phases") or []
    modes = {str(p.get("mode", "")).upper() for p in phases}
    swiss = sum(int(p.get("rounds") or 0) for p in phases if str(p.get("type", "")).upper() == "SWISS")
    cut = [p for p in phases if str(p.get("type", "")).upper() != "SWISS"]
    return modes, swiss, cut


def est_rounds(n_players, swiss, cut):
    if swiss:
        r = swiss
    else:
        r = max(1, math.ceil(math.log2(max(n_players, 2))))
    top = 0
    for p in cut:
        size = p.get("rounds") or p.get("size")
        top += int(size) if isinstance(size, int) and size < 8 else 3
    return r, top


def main():
    print(f"dry_run={DRY} min_players>{MIN_PLAYERS} window {START_FROM_H}:00-{END_BY_H}:00 SGT")
    items = upcoming()
    print(f"upcoming PTCG tournaments: {len(items)}")
    picks = []
    for i, t in enumerate(items):
        d = get(f"/tournaments/{t['id']}/details")
        if DEBUG and i < 2:
            print("RAW ROW", json.dumps(t)[:600])
            print("RAW DETAILS", json.dumps(d)[:2500])
        t["date"] = d.get("date") or t["attrs"].get("time")
        if not t["date"]:
            print("skip  no date:", t["name"]); continue
        start = parse_dt(t["date"]).astimezone(SGT)
        modes, swiss, cut = phases_info(d)
        players = int(t.get("players") or 0)
        cap = t.get("cap") or d.get("maxPlayers") or d.get("playerCap")
        rounds, top = est_rounds(max(players, MIN_PLAYERS + 1), swiss, cut)
        end = start + timedelta(minutes=(rounds + top) * ROUND_MIN_BO3)
        midnight = start.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=END_BY_H)
        reasons = []
        if "BO3" not in modes:
            reasons.append(f"mode {','.join(sorted(m for m in modes if m)) or '?'}")
        if start.hour < START_FROM_H:
            reasons.append("starts before 7pm")
        if end > midnight:
            reasons.append(f"ends ~{end:%H:%M}")
        if players <= MIN_PLAYERS:
            reasons.append(f"{players} reg (cap {cap})")
        line = (f"{start:%a %d %b %H:%M} SGT | {t['name'][:55]} | {d.get('format')} | "
                f"{players} reg, cap {cap} | {'/'.join(sorted(m for m in modes if m)) or '?'} | "
                f"swiss {swiss or '?'} est {rounds}+{top} rds -> ends ~{end:%H:%M}")
        print(("PICK  " if not reasons else "skip  ") + line + ("" if not reasons else "  [" + "; ".join(reasons) + "]"))
        if not reasons:
            picks.append((t, start, end, players, cap))
    print(f"\n{len(picks)} qualifying")
    if DRY:
        return
    # Posting is enabled only once approved (DRY_RUN=0 and token present).


if __name__ == "__main__":
    sys.exit(main())
