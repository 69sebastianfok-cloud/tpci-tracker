"""TPCi tournament tracker (Regionals, Special Events, International Championships).

Reads RK9's upcoming Pokemon events and each event's TCG tournament page, then posts to
the tournament topic with the RK9 registration link, registration open / close dates,
decklist deadline, fees, and a rough Singapore airfare estimate.

Posts a card when a new event appears, and an update when its registration details
change (opening, closing date, fees, status or the RK9 note).

MODE: check (default) | seed (record current without posting) | digest (post all upcoming)
DRY_RUN=1 prints instead of posting.
"""
import datetime as dt
import html
import json
import os
import re
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

RK9 = "https://www.rk9.gg"
TOKEN = os.environ.get("LEAGUE_BOT_TOKEN", "")
CHAT_ID = os.environ.get("TOURNEY_CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("TOURNEY_THREAD_ID", "14946")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN
MODE = os.environ.get("MODE", "check")
STATE = Path("state/tourney.json")
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124 Safari/537.36"}
TRACK = re.compile(r"Regional|International|Special Event|World", re.I)
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], 1)}

# Rough economy return fares from Singapore, in SGD. Typical ranges, not live prices.
US_WEST = {"seattle", "portland", "san francisco", "san jose", "sacramento", "los angeles",
           "anaheim", "long beach", "san diego", "las vegas", "phoenix", "vancouver", "salt lake city"}
FARES = {
    "AU": ("Australia", 600, 1000), "NZ": ("New Zealand", 800, 1300),
    "UK": ("UK", 1100, 1800), "GB": ("UK", 1100, 1800), "EU": ("Europe", 1100, 1800),
    "US-W": ("US West Coast", 1300, 2000), "US": ("US central/east", 1500, 2400),
    "CA-W": ("Canada West", 1300, 2000), "CA": ("Canada east", 1600, 2400),
    "MX": ("Mexico", 1800, 2800), "LATAM": ("South America", 2000, 3200),
    "ZA": ("South Africa", 1100, 1800), "JP": ("Japan", 500, 900), "KR": ("Korea", 500, 900),
    "ASIA": ("Asia", 300, 800),
}
EUROPE = {"DE", "FR", "IT", "ES", "NL", "BE", "AT", "CH", "PT", "SE", "NO", "DK", "FI", "PL",
          "CZ", "IE", "HU", "GR", "UK", "GB"}
LATAM = {"BR", "CL", "AR", "PE", "CO", "UY", "EC"}
ASIA = {"TW", "HK", "MY", "TH", "PH", "ID", "VN", "SG"}

_preview = []


def get(url):
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.text
        except requests.RequestException as e:
            print(f"fetch retry {attempt + 1}: {url} ({e})")
            time.sleep(4)
    raise RuntimeError(f"could not fetch {url}")


def send(text):
    if DRY:
        print("---- DRY RUN message ----\n" + text + "\n")
        _preview.append(text)
        return
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data={
        "chat_id": CHAT_ID, "message_thread_id": THREAD_ID, "text": text,
        "parse_mode": "HTML", "disable_web_page_preview": "true"}, timeout=30)
    if not r.ok:
        raise RuntimeError(f"Telegram error {r.status_code}: {r.text[:300]}")
    time.sleep(1.5)


def esc(s):
    return html.escape(s or "", quote=False)


# ---------- RK9 ----------

def parse_dates(text):
    """'January 16-17, 2027' / 'February 28-March 1, 2027' / 'December 4-6, 2026' -> (start, end)."""
    m = re.search(r"([A-Z][a-z]+)\s+(\d{1,2})\s*[-–]\s*(?:([A-Z][a-z]+)\s+)?(\d{1,2}),\s*(\d{4})", text)
    if not m:
        m1 = re.search(r"([A-Z][a-z]+)\s+(\d{1,2}),\s*(\d{4})", text)
        if not m1:
            return None, None
        d = dt.date(int(m1[3]), MONTHS[m1[1].lower()], int(m1[2]))
        return d, d
    y = int(m[5])
    sm = MONTHS.get(m[1].lower())
    em = MONTHS.get((m[3] or m[1]).lower())
    if not sm or not em:
        return None, None
    start = dt.date(y if not (sm == 12 and em == 1) else y - 1, sm, int(m[2]))
    end = dt.date(y, em, int(m[4]))
    return start, end


def upcoming():
    soup = BeautifulSoup(get(f"{RK9}/events/pokemon"), "html.parser")
    table = soup.find("table")
    events = []
    if not table:
        print("no upcoming table found")
        return events
    for tr in table.select("tbody tr"):
        links = {a.get_text(strip=True): a.get("href", "") for a in tr.select("a")}
        event_link = next((h for t, h in links.items() if h.startswith("/event/")), None)
        name = next((t for t, h in links.items() if h.startswith("/event/")), "")
        if not event_link or not TRACK.search(name):
            continue
        tcg = links.get("TCG")
        cells = [td.get_text(" ", strip=True) for td in tr.select("td")]
        text = " | ".join(cells)
        start, end = parse_dates(text)
        loc = ""
        for c in cells:
            if re.search(r",\s*[A-Z]{2}$", c) and c != name:
                loc = c
        note = ""
        for c in cells:
            if c not in (name, loc) and len(c) > 40 and not re.match(r"[A-Z][a-z]+ \d", c):
                note = c
        m = re.search(r"(Competitor registration.*)$", text)
        if m and not note:
            note = m[1]
        if note.startswith(name):
            note = note[len(name):].strip()
        events.append({"key": event_link.rsplit("/", 1)[-1], "name": name, "event_url": RK9 + event_link,
                       "tcg_url": RK9 + tcg if tcg else None, "location": loc,
                       "start": start.isoformat() if start else None,
                       "end": end.isoformat() if end else None, "note": note[:400]})
    print(f"rk9 upcoming tracked: {len(events)}")
    return events


def label_value(lines, label):
    """Value lines following a label line, up to the next blank-ish label."""
    for i, line in enumerate(lines):
        if line.lower() == label.lower():
            vals = []
            for nxt in lines[i + 1:i + 3]:
                if re.search(r"\d", nxt):
                    vals.append(nxt)
            return " ".join(vals)
    return ""


def tcg_details(url):
    soup = BeautifulSoup(get(url), "html.parser")
    lines = [l.strip() for l in soup.get_text("\n").split("\n") if l.strip()]
    text = "\n".join(lines)
    clean = lambda s: re.sub(r"\s*\([A-Za-z]+/[A-Za-z_]+\)", "", s)
    d = {"reg_opens": label_value(lines, "Registration opens"),
         "reg_closes": label_value(lines, "Registration closes"),
         "list_closes": label_value(lines, "List submission closes")}
    for k in ("reg_opens", "reg_closes", "list_closes"):
        d[k] = clean(d[k])
    prices = re.findall(r"(Junior|Senior|Masters) division:\s*([^\n]*\d[^\n]*)", text.split("Price", 1)[-1]
                        if "Price" in text else "")
    d["fees"] = " · ".join(f"{k} {v.strip()}" for k, v in prices[:3])
    venue = ""
    if "Venue" in lines:
        i = lines.index("Venue")
        venue = lines[i + 1] if i + 1 < len(lines) else ""
    d["venue"] = venue
    caps = []
    for m in re.finditer(r"(?:capacity|player cap|capped at|limited to|maximum of)[^\n\d]{0,40}([\d][\d,]{1,6})"
                         r"[^\n]{0,60}", text, re.I):
        caps.append(m[0].strip())
    for m in re.finditer(r"([\d][\d,]{1,6})\s+(?:players|competitors|spots|seats)\b[^\n]{0,40}", text, re.I):
        caps.append(m[0].strip())
    d["capacity"] = "; ".join(dict.fromkeys(c[:90] for c in caps))[:200]
    m = re.search(r"\(([A-Za-z]+/[A-Za-z_]+)\)", text)
    d["tz"] = m[1] if m else ""
    low = text.lower()
    closed_at = close_time(d["reg_closes"])
    past_close = closed_at is not None and dt.datetime.now(dt.timezone.utc) > closed_at
    if "sold out" in low:
        status = "Sold out"
    elif "waitlist" in low or "wait list" in low:
        status = "Waitlist"
    elif past_close or "registration is closed" in low or "registration closed" in low:
        status = "Closed"
    elif "go to registration" in low:
        status = "Open"
    elif d["reg_opens"]:
        status = "Not open yet"
    else:
        status = "See RK9"
    d["status"] = status
    return d


TZ_OFFSETS = {"GMT": 0, "UTC": 0, "BST": 1, "WET": 0, "WEST": 1, "CET": 1, "CEST": 2, "EET": 2, "EEST": 3,
              "EST": -5, "EDT": -4, "CST": -6, "CDT": -5, "MST": -7, "MDT": -6, "PST": -8, "PDT": -7,
              "AKST": -9, "HST": -10, "AEST": 10, "AEDT": 11, "ACST": 9.5, "ACDT": 10.5, "AWST": 8,
              "NZST": 12, "NZDT": 13, "BRT": -3, "ART": -3, "CLT": -4, "CLST": -3, "SGT": 8, "JST": 9, "KST": 9}


def close_time(s):
    """'January 13, 2027 11:59 PM EST' -> aware UTC datetime (None if unparseable)."""
    m = re.search(r"([A-Z][a-z]+ \d{1,2}, \d{4})\s+(\d{1,2}:\d{2} [AP]M)\s*([A-Z]{2,5})?", s or "")
    if not m:
        return None
    try:
        local = dt.datetime.strptime(f"{m[1]} {m[2]}", "%B %d, %Y %I:%M %p")
    except ValueError:
        return None
    off = TZ_OFFSETS.get(m[3] or "", -12)  # unknown zone: assume the latest one on earth
    return (local - dt.timedelta(hours=off)).replace(tzinfo=dt.timezone.utc)


# ---------- airfare ----------

def fare_for(location, city):
    cc = (location.rsplit(",", 1)[-1].strip().upper() if "," in location else "")
    c = (city or "").lower()
    if cc == "US":
        key = "US-W" if c in US_WEST else "US"
    elif cc == "CA":
        key = "CA-W" if c in {"vancouver", "calgary", "edmonton"} else "CA"
    elif cc in EUROPE:
        key = "EU" if cc not in ("UK", "GB") else "UK"
    elif cc in LATAM:
        key = "LATAM"
    elif cc in ASIA:
        key = "ASIA"
    else:
        key = cc
    return FARES.get(key)


TZ_REGION = {
    "Europe/London": "UK", "Australia/": "AU", "Pacific/Auckland": "NZ", "America/Mexico_City": "MX",
    "America/Monterrey": "MX", "America/Merida": "MX", "America/Sao_Paulo": "LATAM",
    "America/Santiago": "LATAM", "America/Lima": "LATAM", "America/Bogota": "LATAM",
    "America/Argentina": "LATAM", "America/Vancouver": "CA-W", "America/Toronto": "CA",
    "America/Los_Angeles": "US-W", "America/Phoenix": "US-W", "America/": "US",
    "Europe/": "EU", "Africa/Johannesburg": "ZA", "Asia/Tokyo": "JP", "Asia/Seoul": "KR", "Asia/": "ASIA",
}


def airfare_block(ev, d=None):
    d = d or {}
    city = ev["location"].split(",")[0].strip() if ev["location"] else ""
    fare = fare_for(ev["location"], city) if ev["location"] else None
    if not fare and d.get("tz"):
        for prefix, key in TZ_REGION.items():
            if d["tz"].startswith(prefix):
                fare = FARES.get(key)
                break
        if not city:
            city = d["tz"].split("/")[-1].replace("_", " ")
    if not ev.get("start"):
        return ""
    start, end = dt.date.fromisoformat(ev["start"]), dt.date.fromisoformat(ev["end"])
    out1, out2 = start - dt.timedelta(days=2), start - dt.timedelta(days=1)
    back1, back2 = end + dt.timedelta(days=1), end + dt.timedelta(days=2)
    def span(a, b):
        return f"{a.day}–{b.strftime('%-d %b')}" if a.month == b.month else f"{a.strftime('%-d %b')}–{b.strftime('%-d %b')}"
    if fare:
        region, lo, hi = fare
        price = f"~SGD {lo:,}–{hi:,} return, economy ({region})"
    else:
        price = "no estimate for this region yet"
    return (f"✈️ Est. airfare SIN ⇄ {esc(city)}: {price}\n"
            f"    Fly out {span(out1, out2)} · Return {span(back1, back2)}\n"
            f"    <i>Assumes arriving 1–2 days before player check-in and flying home 1–2 days "
            f"after the event. Rough typical fares, not live prices.</i>")


# ---------- posts ----------

def date_range(ev):
    if not ev.get("start"):
        return "Dates TBC"
    s, e = dt.date.fromisoformat(ev["start"]), dt.date.fromisoformat(ev["end"])
    if s == e:
        return s.strftime("%a %-d %b %Y")
    if s.month == e.month:
        return f"{s.day}–{e.day} {e.strftime('%b %Y')}"
    return f"{s.strftime('%-d %b')} – {e.strftime('%-d %b %Y')}"


def card(ev, d, title_prefix="🏆"):
    lines = [f"{title_prefix} <b>{esc(ev['name'])}</b>",
             f"📅 {date_range(ev)} · 📍 {esc(ev['location'] or (d.get('tz', '').split('/')[-1].replace('_', ' ')) or 'TBC')}"
             + (f" ({esc(d.get('venue'))})" if d.get("venue") else "")]
    reg = f"📝 Registration: <b>{esc(d.get('status'))}</b>"
    if d.get("reg_opens"):
        reg += f" · Opens {esc(d['reg_opens'])}"
    if d.get("reg_closes"):
        reg += f" · Closes {esc(d['reg_closes'])}"
    lines.append(reg)
    if ev.get("note"):
        lines.append(f"ℹ️ {esc(ev['note'])}")
    if d.get("list_closes"):
        lines.append(f"🗂 Decklist due {esc(d['list_closes'])}")
    if d.get("fees"):
        lines.append(f"💵 Fees: {esc(d['fees'])}")
    if d.get("capacity"):
        lines.append(f"👥 Capacity: {esc(d['capacity'])}")
    ab = airfare_block(ev, d)
    if ab:
        lines.append(ab)
    links = []
    if ev.get("tcg_url"):
        links.append(f'<a href="{ev["tcg_url"]}">TCG registration (RK9)</a>')
    links.append(f'<a href="{ev["event_url"]}">Event page</a>')
    lines.append("🔗 " + " · ".join(links))
    return "\n".join(lines)


WATCH = ["status", "reg_opens", "reg_closes", "fees", "capacity", "list_closes", "note"]


def snapshot(ev, d):
    return {"status": d.get("status"), "reg_opens": d.get("reg_opens"), "reg_closes": d.get("reg_closes"),
            "fees": d.get("fees"), "capacity": d.get("capacity"), "list_closes": d.get("list_closes"), "note": ev.get("note"),
            "start": ev.get("start")}


def main():
    state = json.loads(STATE.read_text()) if STATE.exists() else {"events": {}}
    print(f"mode={MODE} dry={DRY}")
    evs = sorted(upcoming(), key=lambda e: e.get("start") or "9999")
    cards = []
    for ev in evs:
        d = tcg_details(ev["tcg_url"]) if ev.get("tcg_url") else {"status": "See RK9"}
        snap = snapshot(ev, d)
        old = state["events"].get(ev["key"])
        print(f"  {ev['key']}: {snap}")
        if MODE == "digest":
            cards.append(card(ev, d))
        elif MODE == "check":
            if old is None:
                send("🆕 <b><u>EVENT DETAILS ANNOUNCED</u></b>\n\n" + card(ev, d))
            else:
                changed = [k for k in WATCH if (old.get(k) or "") != (snap.get(k) or "")]
                new_status = snap.get("status")
                if "status" in changed and new_status in ("Closed", "Sold out", "Waitlist", "Open"):
                    icon, word = {"Closed": ("🔒", "REGISTRATION CLOSED"), "Sold out": ("🚫", "SOLD OUT"),
                                  "Waitlist": ("⏳", "WAITLIST ONLY"),
                                  "Open": ("✅", "REGISTRATION NOW OPEN")}[new_status]
                    if new_status == "Open":
                        msg = f"{icon} <b><u>{word}</u></b>\n\n" + card(ev, d)
                    else:
                        msg = (f"{icon} <b><u>{word}</u></b>: {esc(ev['name'])}\n"
                               f"📅 {date_range(ev)} · 📍 {esc(ev['location'] or 'TBC')}")
                        if new_status == "Closed" and d.get("reg_closes"):
                            msg += f"\nClosed {esc(d['reg_closes'])}"
                        if ev.get("tcg_url"):
                            msg += f'\n🔗 <a href="{ev["tcg_url"]}">RK9 page</a>'
                    send(msg)
                    # the open alert already carries the full card, so skip a second update
                    changed = [] if new_status == "Open" else [k for k in changed if k != "status"]
                if changed and not old.get("reg_opens") and not old.get("reg_closes") and (
                        snap.get("reg_opens") or snap.get("reg_closes")):
                    send("🗓 <b><u>REGISTRATION DATES ANNOUNCED</u></b>\n\n" + card(ev, d))
                    changed = []
                elif changed and any(k in changed for k in ("reg_opens", "reg_closes")):
                    send("🗓 <b><u>REGISTRATION DATES UPDATED</u></b>\n\n" + card(ev, d))
                    changed = []
                if changed:
                    names = {"status": "status", "reg_opens": "opening date", "reg_closes": "closing date",
                             "fees": "fees", "capacity": "capacity", "list_closes": "decklist deadline", "note": "RK9 notice"}
                    what = ", ".join(names[k] for k in changed)
                    send(f"🔔 <b>Registration update</b> ({what})\n\n" + card(ev, d))
        state["events"][ev["key"]] = snap
    if MODE == "digest" and cards:
        header = "🗓 <b>Upcoming TPCi tournaments</b> (Regionals, Special Events, ICs)"
        msg = header
        for c in cards:
            if len(msg) + len(c) > 3800:
                send(msg)
                msg = header + " (cont.)"
            msg += "\n\n" + c
        send(msg)
    if not DRY:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
