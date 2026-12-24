"""Limitless online tournament alerts for the Pokemon group (topic 63411).

Posts every upcoming PTCG online tournament on play.limitlesstcg.com that starts between
19:00 and 23:59 Singapore time, once it is within LOOKAHEAD_DAYS of starting. No player minimum.

Per tournament:
  1. NEW post with SGT start / estimated end, players, prizes, format, BO1/BO3, registration status.
  2. CLOSING reply (to the NEW post) within REMIND_MIN minutes of start while registration is open.
  3. CLOSED reply (to the NEW post) when Limitless shows registration closed or the event goes live.

DRY_RUN=1 (default) prints the messages and saves nothing.
"""
import html as htmllib
import json
import math
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

PLAY = "https://play.limitlesstcg.com"
SGT = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker)"}
START_FROM_H, START_TO_H = 19, 24
LOOKAHEAD_DAYS = int(os.environ.get("LOOKAHEAD_DAYS", "7"))
REMIND_MIN = int(os.environ.get("REMIND_MIN", "60"))
TOKEN = os.environ.get("TPCI_BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("THREAD_ID", "63411")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN
SAMPLE = os.environ.get("SAMPLE", "0") == "1"
STATE = Path("state/challenge.json")


def clean(h):
    h = re.sub(r"<(script|style).*?</\1>", " ", h, flags=re.S)
    h = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", " . ", h)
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


def details(tid, name=""):
    t = clean(requests.get(f"{PLAY}/tournament/{tid}/details", headers=UA, timeout=60).text)
    i = t.find("Tournament Structure")
    s = t[i:t.find("Help How to Play")] if i >= 0 else ""
    body = t[:i] if i >= 0 else t
    d = {"swiss": None, "swiss_mode": None, "swiss_min": None, "top": None, "top_rounds": None,
         "top_mode": None, "top_min": None}
    sw = re.search(r"(\d+) Swiss Rounds? - (BO\d)\s*(?:(\d+) minutes|untimed)?", s)
    if sw:
        d.update(swiss=int(sw.group(1)), swiss_mode=sw.group(2), swiss_min=int(sw.group(3)) if sw.group(3) else None)
    elif ("Swiss" in s or not s) and re.search(r"best[- ]of[- ]3|\bBo3\b", body, re.I) and not re.search(r"best[- ]of[- ]1|\bBo1\b", body, re.I):
        d["swiss_mode"] = "BO3"
    elif ("Swiss" in s or not s) and re.search(r"best[- ]of[- ]1|\bBo1\b", body + s, re.I):
        d["swiss_mode"] = "BO1"
    adv = re.search(r"(\d+) players advance", s)
    if adv:
        d["top"] = int(adv.group(1))
    se = re.search(r"(?:(\d+) )?Single Elimination (?:Bracket|Rounds?) - (BO\d)\s*(?:(\d+) minutes)?", s)
    if se:
        d.update(top_rounds=int(se.group(1)) if se.group(1) else None, top_mode=se.group(2),
                 top_min=int(se.group(3)) if se.group(3) else None)
        if not d["top"] and d["top_rounds"]:
            d["top"] = 2 ** d["top_rounds"]
    d["prize"] = prize(name, body)
    return d


AMOUNT = r"(?:US)?\$\s?\d[\d,]*(?:\.\d\d)?(?:\s?USD)?|\d+\+?\s*(?:TCG Live |PTCGL |game |prize )?codes?|\d+\s*(?:USD|EUR|€|£)"


def prize(name, body):
    txt = re.sub(r"\s*\.\s*(\.\s*)+", ". ", body)
    for m in re.finditer(r"(?:Prizes?|Prizing|Payout|Rewards?)\b\s*[:\-–]?\s*(.{5,200}?)(?:\.\s|$)", txt, re.I):
        if re.search(AMOUNT, m.group(1), re.I) or re.search(r"\b1st\b|1\. ?place|first place", m.group(1), re.I):
            return re.sub(r"\s+", " ", m.group(1)).strip(" .:-")[:180]
    seen = []
    for h in re.findall(AMOUNT, name + " . " + txt, re.I):
        h = h.strip()
        if h.lower() not in [x.lower() for x in seen]:
            seen.append(h)
    return ", ".join(seen[:4])


def est_end(r, d):
    n = max(r["players"], 4)
    if not d["swiss"] and d["top_mode"] and not d["swiss_mode"]:
        rounds = math.ceil(math.log2(n))
        return r["start"] + timedelta(minutes=rounds * ((d["top_min"] or (50 if d["top_mode"] == "BO3" else 30)) + 5)), 0
    swiss = d["swiss"] or max(3, math.ceil(math.log2(n)))
    sm = d["swiss_min"] or (50 if d["swiss_mode"] == "BO3" else 30)
    minutes = swiss * (sm + 5)
    top = d["top"] if d["top"] and d["top"] < n else 0
    if top >= 2:
        rounds = d["top_rounds"] or int(math.log2(top))
        tm = d["top_min"] or (50 if (d["top_mode"] or d["swiss_mode"]) == "BO3" else 30)
        minutes += rounds * (tm + 5)
    return r["start"] + timedelta(minutes=minutes), swiss


def t12(dt):
    return f"{dt:%I:%M%p}".lstrip("0").replace("AM", "am").replace("PM", "pm")


def day(dt):
    return f"{dt:%a} {dt.day} {dt:%b}"


def reg_line(r):
    if r["reg_open"]:
        return "🟢 Registration OPEN"
    if r["start"] - datetime.now(SGT) <= timedelta(hours=2):
        return "🔴 <b>Registration CLOSED</b>"
    return "⚪ Registration not open yet"


def new_post(r, d):
    end, swiss = est_end(r, d)
    mode = d["swiss_mode"] or d["top_mode"] or "?"
    if not d["swiss"] and d["top_mode"] and not d["swiss_mode"]:
        struct = f"Single elimination, {d['top_mode']}"
    else:
        struct = f"{swiss} Swiss rounds, {mode}" + (f" ({d['swiss_min']} min)" if d["swiss_min"] else "")
    if d["swiss"] and d["top"] and d["top"] >= 2:
        struct += f" → Top {d['top']}" + (f" {d['top_mode']}" if d["top_mode"] else "")
    cap = f" / {r['cap']} cap" if r["cap"] else ""
    end_day = "" if end.date() == r["start"].date() else f" ({day(end)})"
    return "\n".join([
        "<b>🆕 ONLINE TOURNAMENT</b>",
        "",
        f"🏆 <b>{esc(r['name'])}</b>",
        f"👤 {esc(r['org'])}",
        "",
        f"📅 <b>{day(r['start'])} · Singapore time</b>",
        f"🕖 Start: <b>{t12(r['start'])}</b>",
        f"🏁 Est. end: <b>~{t12(end)}</b>{end_day}",
        "",
        f"👥 Players: {r['players']} registered{cap}",
        f"🎁 Prizes: {esc(d['prize']) or 'see tournament page'}",
        f"🃏 Format: {esc(r['format'] or 'see page')} · {esc(r['platform'] or 'online')}",
        f"⚔️ <b>{mode}</b> · {struct}",
        reg_line(r),
        "",
        f"🔗 {PLAY}/tournament/{r['id']}/details",
        "<i>End time is an estimate from the current registrations.</i>",
    ])


def send(text, reply_to=None):
    if DRY:
        print(f"----- [dry-run] message{' (reply to ' + str(reply_to) + ')' if reply_to else ''} -----\n{text}\n")
        return 1
    data = {"chat_id": CHAT_ID, "message_thread_id": THREAD_ID, "text": text,
            "parse_mode": "HTML", "disable_web_page_preview": "true"}
    if reply_to:
        data["reply_parameters"] = json.dumps({"message_id": reply_to, "allow_sending_without_reply": True})
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data=data, timeout=60)
    if not r.ok:
        print("telegram error", r.status_code, r.text[:300])
        return None
    return r.json()["result"]["message_id"]


def main():
    now = datetime.now(SGT)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    up = table("/tournaments/upcoming")
    ongoing = table("/tournaments/ongoing")
    window = sorted((r for r in up.values() if START_FROM_H <= r["start"].hour < START_TO_H
                     and r["start"] - now <= timedelta(days=LOOKAHEAD_DAYS)), key=lambda x: x["start"])
    print(f"dry_run={DRY}; {len(up)} upcoming, {len(ongoing)} ongoing, {len(window)} in window, {len(state)} tracked")

    for r in window:
        if r["id"] in state:
            continue
        if not r["reg_open"] and r["start"] - now <= timedelta(hours=2):
            continue  # already closed, too late to join
        mid = send(new_post(r, details(r["id"], r["name"])))
        if mid:
            state[r["id"]] = {"name": r["name"], "start": r["start"].isoformat(), "msg": mid,
                              "closing": False, "closed": False}

    for tid, s in list(state.items()):
        start = datetime.fromisoformat(s["start"])
        r = up.get(tid)
        live = tid in ongoing
        title = f"🏆 <b>{esc(s['name'])}</b>\n🕖 {day(start)}, {t12(start)} (SGT)"
        if r and r["reg_open"] and not s["closing"] and not s["closed"] \
                and timedelta(0) < start - now <= timedelta(minutes=REMIND_MIN):
            mins = max(1, int((start - now).total_seconds() // 60))
            if send(f"⏳ <b>REGISTRATION CLOSING SOON</b> — starts in ~{mins} min. Check-in is open!\n"
                    f"{title}\n👥 {r['players']} registered\n🔗 {PLAY}/tournament/{tid}/register", s["msg"]):
                s["closing"] = True
        if not s["closed"] and ((r and not r["reg_open"] and now >= start - timedelta(hours=2)) or live
                                or (r is None and now >= start)):
            players = (r or ongoing.get(tid) or {}).get("players")
            if send(f"🔴 <b>REGISTRATION CLOSED</b>\n{title}" + (f"\n👥 Final: {players} players" if players else ""), s["msg"]):
                s["closed"] = True
        if now - start > timedelta(days=1):
            del state[tid]

    if SAMPLE and window:
        r = window[0]
        start = r["start"]
        title = f"🏆 <b>{esc(r['name'])}</b>\n🕖 {day(start)}, {t12(start)} (SGT)"
        print("===== SAMPLE follow-up replies for the first one =====")
        send(f"⏳ <b>REGISTRATION CLOSING SOON</b> — starts in ~60 min. Check-in is open!\n{title}\n"
             f"👥 {r['players']} registered\n🔗 {PLAY}/tournament/{r['id']}/register", "<first post>")
        send(f"🔴 <b>REGISTRATION CLOSED</b>\n{title}\n👥 Final: {r['players']} players", "<first post>")

    if not DRY:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
