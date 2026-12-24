"""Limitless online 'challenge' alerts for the Pokemon group (topic 63411).

Rules: upcoming PTCG online tournaments on play.limitlesstcg.com that start between
19:00 and 23:59 Singapore time (any day) with at least MIN_PLAYERS registered.
BO1 or BO3; finishing late is fine.

Alerts, each posted once per tournament:
  1. NEW       - when a tournament first meets the rules
  2. CLOSING   - within REMIND_MIN minutes of start while registration is still open
  3. CLOSED    - when Limitless shows registration closed
  4. STARTED   - when the tournament moves to Ongoing (combined with CLOSED if both at once)

DRY_RUN=1 (default) prints the messages and saves nothing. SAMPLE=1 prints example
messages for the best current candidate even if it is under the player minimum.
"""
import html as htmllib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

PLAY = "https://play.limitlesstcg.com"
SGT = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker)"}
MIN_PLAYERS = int(os.environ.get("MIN_PLAYERS", "32"))
START_FROM_H, START_TO_H = 19, 24
REMIND_MIN = int(os.environ.get("REMIND_MIN", "60"))
TOKEN = os.environ.get("TPCI_BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("THREAD_ID", "63411")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN
SAMPLE = os.environ.get("SAMPLE", "0") == "1"
STATE = Path("state/challenge.json")


def clean(h):
    h = re.sub(r"<(script|style).*?</\1>", " ", h, flags=re.S)
    return htmllib.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))).strip()


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def table(path):
    h = requests.get(f"{PLAY}{path}", params={"game": "PTCG"}, headers=UA, timeout=60).text
    rows = {}
    for row in re.findall(r"<tr data-platform=.*?</tr>", h, flags=re.S):
        a = {k: htmllib.unescape(v) for k, v in re.findall(r'data-([a-z-]+)="([^"]*)"', row.split(">", 1)[0])}
        m = re.search(r"/tournament/([0-9a-f]{24})/", row)
        if not m or not a.get("date"):
            continue
        tips = re.findall(r'data-tooltip="([^"]*)"', row)
        cap = re.search(r"(\d+)\s*/\s*(\d+)", clean(row))
        rows[m.group(1)] = {
            "id": m.group(1), "name": a.get("name", ""), "org": a.get("organizer", ""),
            "start": datetime.fromisoformat(a["date"].replace("Z", "+00:00")).astimezone(SGT),
            "players": int(a.get("players") or 0), "cap": int(cap.group(2)) if cap else None,
            "reg_open": "register open" in row,
            "platform": tips[0] if tips else "", "format": tips[1] if len(tips) > 1 else "",
        }
    return rows


def structure(tid):
    t = clean(requests.get(f"{PLAY}/tournament/{tid}/details", headers=UA, timeout=60).text)
    s = t[t.find("Tournament Structure"):t.find("Help How to Play")] if "Tournament Structure" in t else ""
    parts = []
    sw = re.search(r"(\d+) Swiss Rounds? - (BO\d)\s*(?:(\d+) minutes)?", s)
    if sw:
        parts.append(f"{sw.group(1)} Swiss rounds {sw.group(2)}" + (f" ({sw.group(3)} min)" if sw.group(3) else ""))
    adv = re.search(r"(\d+) players advance", s)
    se = re.search(r"Single Elimination (?:Bracket|Rounds?) - (BO\d)", s)
    if adv or se:
        parts.append("Top " + (adv.group(1) if adv else "cut") + (f" {se.group(1)}" if se else ""))
    return " → ".join(parts) or "See details page"


def when(dt):
    return f"{dt:%a %d %b}, {dt:%I:%M%p}".replace(" 0", " ").replace("AM", "am").replace("PM", "pm")


def card(r, header):
    cap = f" / {r['cap']}" if r["cap"] else ""
    return "\n".join([
        f"<b>{header}</b>",
        "",
        f"🏆 <b>{esc(r['name'])}</b>",
        f"👤 {esc(r['org'])}",
        f"🕖 {when(r['start'])} (SGT)",
        f"👥 {r['players']}{cap} registered",
        f"🃏 {esc(r.get('format') or 'Format: see page')} · {esc(r.get('platform') or '')}",
        f"⚔️ {esc(r.get('structure') or 'See details page')}",
        f"🔗 {PLAY}/tournament/{r['id']}/details",
    ])


def send(text):
    if DRY:
        print("----- [dry-run] message -----\n" + text + "\n")
        return True
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", timeout=60, data={
        "chat_id": CHAT_ID, "message_thread_id": THREAD_ID, "text": text,
        "parse_mode": "HTML", "disable_web_page_preview": "true"})
    if not r.ok:
        print("telegram error", r.status_code, r.text[:300])
    return r.ok


def in_window(dt):
    return START_FROM_H <= dt.hour < START_TO_H


def main():
    now = datetime.now(SGT)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    up = table("/tournaments/upcoming")
    ongoing = table("/tournaments/ongoing")
    print(f"dry_run={DRY} min_players={MIN_PLAYERS}; {len(up)} upcoming, {len(ongoing)} ongoing, {len(state)} tracked")

    window = [r for r in up.values() if in_window(r["start"])]
    for r in sorted(window, key=lambda x: x["start"]):
        print(f"  window: {when(r['start'])} | {r['players']}{'/'+str(r['cap']) if r['cap'] else ''} | {r['name'][:60]}")

    # 1. NEW
    for r in window:
        if r["id"] in state or r["players"] < MIN_PLAYERS:
            continue
        r["structure"] = structure(r["id"])
        if send(card(r, "🆕 NEW ONLINE CHALLENGE")):
            state[r["id"]] = {"name": r["name"], "start": r["start"].isoformat(), "structure": r["structure"],
                              "closing": False, "closed": False, "started": False}

    # 2-4. follow-ups for tracked tournaments
    for tid, s in list(state.items()):
        start = datetime.fromisoformat(s["start"])
        r = up.get(tid) or ongoing.get(tid)
        if r:
            r["structure"] = s.get("structure")
        is_on = tid in ongoing
        if r and not is_on and r["reg_open"] and not s["closing"] and timedelta(0) < start - now <= timedelta(minutes=REMIND_MIN):
            mins = int((start - now).total_seconds() // 60)
            if send(card(r, f"⏳ REGISTRATION CLOSING — starts in about {mins} min. Check-in is open!")):
                s["closing"] = True
        closed_now = not s["closed"] and r is not None and (not r["reg_open"] or is_on)
        started_now = not s["started"] and is_on
        if closed_now and started_now:
            if send(card(r, "🔒 REGISTRATION CLOSED · ▶️ TOURNAMENT HAS STARTED")):
                s["closed"] = s["started"] = True
        elif closed_now:
            if send(card(r, "🔒 REGISTRATION CLOSED")):
                s["closed"] = True
        elif started_now:
            if send(card(r, "▶️ TOURNAMENT HAS STARTED — good luck everyone!")):
                s["started"] = True
        if now - start > timedelta(days=1) or (r is None and now > start + timedelta(hours=2)):
            del state[tid]

    if SAMPLE and window:
        r = max(window, key=lambda x: x["players"])
        r["structure"] = structure(r["id"])
        print("===== SAMPLE messages (best current candidate, ignoring the player minimum) =====")
        for h in ["🆕 NEW ONLINE CHALLENGE", "⏳ REGISTRATION CLOSING — starts in about 60 min. Check-in is open!",
                  "🔒 REGISTRATION CLOSED", "▶️ TOURNAMENT HAS STARTED — good luck everyone!"]:
            print("----- sample -----\n" + card(r, h) + "\n")

    if not DRY:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(state, indent=2))


if __name__ == "__main__":
    main()
