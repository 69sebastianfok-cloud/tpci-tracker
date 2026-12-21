"""TPCi tracker: posts Limitless results to the MP Pokemon / Team Nakayoshi group.

MODE=online  Limitless Online events with more than 64 players (run once daily, 6am SGT).
             Posts the winner's decklist, matchups and a link to the tournament page,
             plus a screenshot of the winner's matches page.
MODE=big     Big tournaments (Regionals, NAIC, EUIC, LAIC, World Championships, Special Events).
             Posts one link message when a new result appears. Champions League is Japan, not here.

DRY_RUN=1 (default) prints what would be posted and writes files to out/. Nothing is sent.
"""

import datetime as dt
import json
import os
import re
from pathlib import Path

import requests

API = "https://play.limitlesstcg.com/api"
PLAY = "https://play.limitlesstcg.com"
SITE = "https://limitlesstcg.com"
GAME = "PTCG"
MIN_PLAYERS = 65  # "above 64 pax"
BIG_KEYWORDS = ("Regional", "NAIC", "EUIC", "LAIC", "World Championships", "Special Event")

STATE = Path("state/posted.json")
OUT = Path("out")
OUT.mkdir(exist_ok=True)

TOKEN = os.environ.get("TPCI_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TPCI_CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("TPCI_THREAD_ID", "23449")
MODE = os.environ.get("MODE", "online")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN


def api(path, **params):
    r = requests.get(f"{API}{path}", params=params or None, timeout=60)
    r.raise_for_status()
    return r.json()


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"posted": []}


def save_state(state):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2))


def tg(method, data, files=None):
    if DRY:
        print(f"[dry-run] {method}: {json.dumps(data, ensure_ascii=False)[:1500]}")
        return
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}",
                      data=data, files=files, timeout=60)
    r.raise_for_status()


def base_params():
    p = {"chat_id": CHAT_ID}
    if THREAD_ID:
        p["message_thread_id"] = THREAD_ID
    return p


def send_text(text):
    tg("sendMessage", {**base_params(), "text": text[:4096],
                       "disable_web_page_preview": "true"})


def send_photo(path, caption):
    if DRY:
        print(f"[dry-run] sendPhoto {path}: {caption[:200]}")
        return
    with open(path, "rb") as f:
        tg("sendPhoto", {**base_params(), "caption": caption[:1024]}, {"photo": f})


def deck_name(entry):
    d = entry.get("deck")
    if isinstance(d, dict):
        return d.get("name") or "Unknown"
    return str(d or "Unknown")


def format_decklist(dl):
    if not isinstance(dl, dict):
        return "(decklist not available)"
    lines = []
    for section in ("pokemon", "trainer", "energy"):
        cards = dl.get(section) or []
        if not cards:
            continue
        total = sum(int(c.get("count", 0)) for c in cards)
        lines.append(f"\n{section.title()} ({total})")
        lines += [f"{c.get('count')} {c.get('name')}" for c in cards]
    return "\n".join(lines).strip() or f"(decklist format not recognised: {list(dl)[:8]})"


def matchups(tid, winner_id, names, decks):
    rows = api(f"/tournaments/{tid}/pairings")
    out = []
    counts = {}
    for m in sorted(rows, key=lambda m: (m.get("phase", 0), m.get("round", 0))):
        p1, p2 = str(m.get("player1")), str(m.get("player2") or "")
        if winner_id not in (p1, p2) or not p2:
            continue
        opp = p2 if p1 == winner_id else p1
        w = str(m.get("winner"))
        res = "W" if w == winner_id else ("T" if w == "0" else "L")
        phase = m.get("phase", 1)
        counts[phase] = counts.get(phase, 0) + 1
        label = f"Swiss {counts[phase]}" if phase == 1 else f"Top cut {counts[phase]}"
        out.append(f"{label}: {res} vs {decks.get(opp, 'Unknown')} ({names.get(opp, '?')})")
    return out


def screenshot(tid, handle, path):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 900, "height": 1200})
        page.goto(f"{PLAY}/tournament/{tid}/player/{handle}", wait_until="networkidle")
        page.screenshot(path=path, full_page=True)
        browser.close()


def run_online(state):
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=2)
    posted = set(state["posted"])
    events = api("/tournaments", game=GAME, limit=200)
    candidates = []
    for t in events:
        if t.get("players", 0) < MIN_PLAYERS or str(t["id"]) in posted:
            continue
        try:
            when = dt.datetime.fromisoformat(str(t["date"]).replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt.timezone.utc)
            if when < cutoff:
                continue
        except (KeyError, ValueError):
            continue
        candidates.append(t)
    print(f"online: {len(candidates)} candidate events above {MIN_PLAYERS - 1} players")

    for t in candidates:
        tid = str(t["id"])
        details = api(f"/tournaments/{tid}/details")
        if not details.get("isOnline"):
            continue
        standings = api(f"/tournaments/{tid}/standings")
        winner = next((s for s in standings if s.get("placing") == 1), None)
        if not winner:
            continue
        wid = str(winner["player"])
        names = {str(s["player"]): s.get("name", "?") for s in standings}
        decks = {str(s["player"]): deck_name(s) for s in standings}
        print(f"winner of {t['name']}: {names[wid]} | {deck_name(winner)}; keys={list(winner.get('decklist') or {})[:8]}")

        text = (
            f"🏆 {t['name']} (Limitless Online, {t['players']} players)\n"
            f"Winner: {names[wid]} | {deck_name(winner)}\n"
            f"Full results: {PLAY}/tournament/{tid}/standings\n\n"
            f"{format_decklist(winner.get('decklist'))}\n\n"
            "Matchups\n" + "\n".join(matchups(tid, wid, names, decks))
        )
        send_text(text)

        shot = OUT / f"{tid}.png"
        try:
            screenshot(tid, winner["player"], str(shot))
            send_photo(str(shot), f"Matchups: {names[wid]} ({deck_name(winner)})")
        except Exception as exc:  # the text post still goes out
            print(f"screenshot failed for {tid}: {exc}")

        state["posted"].append(tid)


def run_big(state):
    posted = set(state["posted"])
    html = requests.get(f"{SITE}/tournaments?game=POKEMON", timeout=60).text
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        link = re.search(r'href="/tournaments/(\d+)', row)
        if not link:
            continue
        tid = link.group(1)
        label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", row)).strip()
        if not any(k in label for k in BIG_KEYWORDS) or tid in posted:
            continue
        print(f"new big tournament: {label[:120]} -> {SITE}/tournaments/{tid}")
        send_text(f"🏆 New result: {label[:200]}\n{SITE}/tournaments/{tid}")
        state["posted"].append(tid)


def seed_big(state):
    """Mark every current big-tournament result as seen, without posting anything."""
    html = requests.get(f"{SITE}/tournaments?game=POKEMON", timeout=60).text
    seen = set(state["posted"])
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        link = re.search(r'href="/tournaments/(\d+)', row)
        label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", row)).strip()
        if link and any(k in label for k in BIG_KEYWORDS):
            seen.add(link.group(1))
    state["posted"] = sorted(seen)
    print(f"seeded {len(state['posted'])} existing results without posting")


def main():
    state = load_state()
    print(f"mode={MODE} dry_run={DRY}")
    if MODE == "seed":
        seed_big(state)
        save_state(state)
        return 0
    if MODE == "big":
        run_big(state)
    else:
        run_online(state)
    if not DRY:
        save_state(state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
