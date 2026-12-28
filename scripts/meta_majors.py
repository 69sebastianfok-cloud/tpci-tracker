"""Matchup records from TPCi majors on labs.limitlesstcg.com (prints only).

Which majors: Regionals, International Championships and Special Events (Masters) listed on the Labs home page
whose last day is within the last DAYS days (same window as meta_matchups), plus any event ids in
data/labs_config.json "include", minus "exclude". Champions League / Japanese events are never included.

For each event it reads the Metagame page (deck list) and every deck's Matchups page (W-L-T vs each opposing deck).
Output lines are tab-separated:
  EVENT  id  name  last_day  players
  MAJ    event_id  deck  opponent  matches  wins  losses  ties  win%     (ties = 1/3 win; best-of-3 matches)
  CHECK  event_id  deck  total_w  total_l  total_t  (deck's headline record, to cross-check the table sums)
"""
import datetime as dt
import html
import json
import re
import sys
import time
from pathlib import Path

import requests

BASE = "https://labs.limitlesstcg.com"
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker majors)"}
DAYS = 21
MONTHS = {m: i for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August", "September",
                                      "October", "November", "December"], 1)}
cfg_path = Path("data/labs_config.json")
cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
DAYS = int(cfg.get("days", DAYS))
today = dt.date.today()


def get(url):
    for i in range(5):
        r = requests.get(url, headers=UA, timeout=60)
        if r.status_code == 429:
            time.sleep(10 * (i + 1))
            continue
        r.raise_for_status()
        r.encoding = "utf-8"
        return r.text
    r.raise_for_status()


def text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def last_day(s):
    # "December 4–6, 2026", "May 30–June 1, 2026", "March 7–9, 2025", "June 14, 2026"
    m = re.search(r"([A-Z][a-z]+) (\d{1,2})(?:\s*[–-]\s*(?:([A-Z][a-z]+) )?(\d{1,2}))?, (\d{4})", s)
    if not m or m.group(1) not in MONTHS:
        return None
    mon = MONTHS.get(m.group(3) or m.group(1))
    day = int(m.group(4) or m.group(2))
    return dt.date(int(m.group(5)), mon, day)


home = get(BASE + "/")
events = {}
for m in re.finditer(r'<a[^>]+href="/(\d{4})/standings"[^>]*>(.*?)</a>', home, re.S):
    eid, label = m.group(1), text(m.group(2))
    events[eid] = label
want = []
for eid, label in events.items():
    if eid in cfg.get("exclude", []):
        continue
    major = re.search(r"Regional Championship|International Championship|Special Event", label) and not re.search(r"Champions League|Japan", label)
    end = last_day(label)
    recent = end is not None and 0 <= (today - end).days <= DAYS
    if eid in cfg.get("include", []) or (major and recent):
        want.append((eid, label, end))
print(f"{len(events)} events on Labs home; majors in the last {DAYS} days or included: {[w[0] for w in want]}")
if not want:
    print("NO_MAJORS")
    sys.exit(0)

for eid, label, end in want:
    meta = get(f"{BASE}/{eid}/decks")
    name = text(re.search(r"<title>(.*?)</title>", meta, re.S).group(1)).split("–")[0].replace("Metagame:", "").strip() if "<title>" in meta else label
    players = re.search(r"([\d,]+) players", text(meta))
    print(f"EVENT\t{eid}\t{label}\t{end}\t{players.group(1).replace(',', '') if players else ''}")
    slugs = sorted(set(re.findall(rf'href="/{eid}/decks/([a-z0-9-]+)"', meta)))
    for sl in slugs:
        try:
            page = get(f"{BASE}/{eid}/decks/{sl}/matchups")
        except Exception as e:  # noqa: BLE001
            print("skip", eid, sl, e)
            continue
        t = re.search(r"<title>(.*?)</title>", page, re.S)
        deck = text(t.group(1)).split("•")[0].strip() if t else sl
        head = re.search(r"(\d+) wins - (\d+) losses - (\d+) ties", text(page))
        if head:
            print(f"CHECK\t{eid}\t{deck}\t{head.group(1)}\t{head.group(2)}\t{head.group(3)}")
        rows_found = 0
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S)
        for row in rows:
            cells = [text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
            rec = next((c for c in cells if re.fullmatch(r"\d+ - \d+ - \d+", c)), None)
            if not cells or rec is None:
                continue
            opp = cells[0]
            if not opp or opp.lower().startswith(("byes", "unknown")):
                continue
            w, l, ti = (int(x) for x in rec.split(" - "))
            n = w + l + ti
            if n == 0 or opp == deck:
                continue
            print(f"MAJ\t{eid}\t{deck}\t{opp}\t{n}\t{w}\t{l}\t{ti}\t{(w + ti / 3) / n * 100:.1f}")
            rows_found += 1
        if rows_found == 0 and not globals().get("_dbg"):
            globals()["_dbg"] = 1
            print("DEBUG no rows parsed for", sl, "; first rows raw:")
            for row in rows[:3]:
                print("DEBUG", repr(row[:1500]))
        time.sleep(0.6)
