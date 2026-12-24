"""Limitless online 'challenge' finder for the Pokemon group (topic 63411).

Reads https://play.limitlesstcg.com/tournaments/upcoming?game=PTCG and each tournament's
details page ("Tournament Structure" block) to find BO3 Swiss events.
DRY_RUN=1 (default) prints only; nothing is sent.
"""
import math
import os
import re
from datetime import datetime, timedelta, timezone

import requests

PLAY = "https://play.limitlesstcg.com"
SGT = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker)"}
MIN_PLAYERS = int(os.environ.get("MIN_PLAYERS", "64"))
DRY = os.environ.get("DRY_RUN", "1") != "0"


def text(html):
    html = re.sub(r"<(script|style).*?</\1>", " ", html, flags=re.S)
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).replace("&amp;", "&")


def upcoming():
    html = requests.get(f"{PLAY}/tournaments/upcoming", params={"game": "PTCG"}, headers=UA, timeout=60).text
    out = []
    for row in re.findall(r"<tr data-platform=.*?</tr>", html, flags=re.S):
        a = dict(re.findall(r'data-([a-z-]+)="([^"]*)"', row.split(">", 1)[0]))
        m = re.search(r"/tournament/([0-9a-f]{24})/", row)
        cap = re.search(r"(\d+)\s*/\s*(\d+)", text(row))
        out.append({"id": m.group(1), "name": a.get("name", ""), "org": a.get("organizer", ""),
                    "platform": a.get("platform", ""), "start": datetime.fromisoformat(a["date"].replace("Z", "+00:00")).astimezone(SGT),
                    "players": int(a.get("players") or 0), "cap": int(cap.group(2)) if cap else None,
                    "reg_open": "register open" in row})
    return out


def structure(tid):
    t = text(requests.get(f"{PLAY}/tournament/{tid}/details", headers=UA, timeout=60).text)
    s = t[t.find("Tournament Structure"):] if "Tournament Structure" in t else ""
    swiss = re.search(r"Swiss (\d+)?\s*Swiss Rounds? - (BO\d)\s*(\d+)? ?minutes", s)
    dyn = re.search(r"Swiss (?:Dynamic|dynamic)[^-]*- (BO\d)\s*(\d+)? ?minutes", s)
    top = re.search(r"(\d+) players? advance", s)
    m = swiss or dyn
    return {
        "swiss_rounds": int(swiss.group(1)) if swiss and swiss.group(1) else None,
        "mode": (m.group(2) if swiss else m.group(1)) if m else None,
        "round_min": int((swiss.group(3) if swiss else m.group(2)) or 50) if m else None,
        "top": int(top.group(1)) if top else 0,
        "raw": s[:260],
    }


def main():
    rows = upcoming()
    print(f"dry_run={DRY}; {len(rows)} upcoming PTCG online tournaments")
    for r in sorted(rows, key=lambda x: x["start"]):
        st = structure(r["id"])
        n = max(r["players"], r["cap"] or 0, MIN_PLAYERS + 1)
        rounds = st["swiss_rounds"] or math.ceil(math.log2(n))
        top_rounds = int(math.log2(st["top"])) if st["top"] >= 2 else 0
        rm = (st["round_min"] or 50) + 5
        end = r["start"] + timedelta(minutes=(rounds + top_rounds) * rm)
        print(f"{r['start']:%a %d %b %H:%M} | {st['mode'] or '?':3} | {r['players']:>3}{'/'+str(r['cap']) if r['cap'] else ''} reg | "
              f"{rounds}sw+{top_rounds}top x{rm}m -> ~{end:%a %H:%M} | reg {'open' if r['reg_open'] else 'not open'} | {r['name'][:50]} ({r['org']})")
        if st["mode"] is None:
            print("      structure text:", st["raw"][:200])


if __name__ == "__main__":
    main()
