"""Singapore league tracker for the MP Pokemon / Team Nakayoshi Telegram group.

Watches the Singapore Pokemon TCG Trainers Website and posts to the league topic:
  * new GBL / UBL / PBL / MBL, Build & Battle and 3v3 / Showdown events, grouped by
    league and by region, with date, store, registration close, lottery results date,
    deck registration deadline and a short "Register" link
  * new league news (registration open, deadlines, waiting lists, results)

Modes (MODE env): check (default) posts what is new; seed marks everything current as
seen without posting; digest posts every upcoming tracked event (one-off); weekly posts the
roundup of next week's events (Mon-Sun), run on Fridays.
DRY_RUN=1 prints and writes previews/league_preview.txt instead of posting.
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

BASE = "https://asia.pokemon-card.com"
SG = f"{BASE}/sg"
TOKEN = os.environ.get("LEAGUE_BOT_TOKEN", "")
CHAT_ID = os.environ.get("LEAGUE_CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("LEAGUE_THREAD_ID", "23356")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN
MODE = os.environ.get("MODE", "check")
STATE = Path("state/league.json")
PREVIEW = Path("previews/league_preview.txt")
SGT = dt.timezone(dt.timedelta(hours=8))
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124 Safari/537.36"}

# League order and label for posts.
LEAGUES = [
    ("Master Ball League", "🟣 Master Ball League (MBL)"),
    ("Premier Ball League", "🔴 Premier Ball League (PBL)"),
    ("Ultra Ball League", "🟡 Ultra Ball League (UBL)"),
    ("Great Ball League", "🔵 Great Ball League (GBL)"),
    ("Build", "🧰 Build & Battle"),
    ("3v3", "👥 3v3 / Showdown"),
]
TRACK = re.compile(r"Great Ball League|Ultra Ball League|Premier Ball League|Master Ball League|"
                   r"Build\s*(?:&|and|&amp;)\s*Battle|3v3|3 vs 3|Showdown|Team Battle", re.I)
NEWS_TRACK = re.compile(r"Ball League|Build\s*(?:&|and)\s*Battle|3v3|Showdown|Team Battle|"
                        r"deck registration|waiting list|lottery|results|registration", re.I)
REGIONS = ["Central", "North", "North East", "East", "West", "Other"]

_preview = []


def get(url, **params):
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, headers=HEADERS, timeout=30)
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.text
        except requests.RequestException as e:
            print(f"fetch retry {attempt + 1}: {url} ({e})")
            time.sleep(3)
    raise RuntimeError(f"could not fetch {url}")


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"events": [], "news": []}


def save_state(state):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n")


def send(text):
    """Send one HTML message to the league topic (or print it in dry-run)."""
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


def send_chunks(header, blocks):
    """Send header + blocks, splitting so each message stays under Telegram's limit."""
    msg = header
    for b in blocks:
        if len(msg) + len(b) + 2 > 3800:
            send(msg)
            msg = header + " (cont.)"
        msg += "\n\n" + b
    send(msg)


# ---------- events ----------

def list_events():
    """All upcoming events on the event search (id, title, store, address)."""
    today = dt.datetime.now(SGT).strftime("%m-%d-%Y")
    out, seen = [], set()
    for page in range(1, 40):
        soup = BeautifulSoup(get(f"{SG}/event-search/search/", pageNo=page, startDate=today), "html.parser")
        links = soup.select("a.eventLink")
        if not links:
            break
        new = 0
        for a in links:
            m = re.search(r"/event-search/(\d+)/", a.get("href", ""))
            if not m or m.group(1) in seen:
                continue
            seen.add(m.group(1))
            new += 1
            txt = lambda sel: (a.select_one(sel).get_text(" ", strip=True) if a.select_one(sel) else "")
            out.append({"id": m.group(1), "title": txt(".eventTitle"),
                        "store": txt(".organizer"), "place": txt(".place")})
        if not new:
            break
    print(f"events listed: {len(out)}")
    return out


# Postal sector (first 2 digits) -> URA-style region, used when the site says "Other Region".
_SECTORS = {
    "Central": list(range(1, 11)) + list(range(14, 42)) + [56, 57, 77, 78],
    "West": [11, 12, 13] + list(range(58, 72)),
    "East": list(range(42, 53)) + [81],
    "North East": [53, 54, 55, 79, 80, 82],
    "North": [72, 73, 75, 76],
}


def region_from_postal(postal):
    sector = int(postal[:2])
    for region, sectors in _SECTORS.items():
        if sector in sectors:
            return region
    return "Other"


def event_details(eid):
    return parse_details(get(f"{SG}/event-search/{eid}/"))


def parse_details(page_html):
    soup = BeautifulSoup(page_html, "html.parser")
    d = {}

    def cell(label):
        for th in soup.select("section#outline th"):
            if th.get_text(strip=True) == label:
                td = th.find_next_sibling("td")
                return td.get_text(" ", strip=True) if td else ""
        return ""

    times = [t.get_text(strip=True) for t in soup.select("header.detailHeader .eventDate time")]
    if times:
        m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})\s+(\d{2}):(\d{2})", times[0])
        if m:
            d["start"] = dt.datetime(int(m[3]), int(m[1]), int(m[2]), int(m[4]), int(m[5]))
        if len(times) > 1:
            d["end_time"] = times[1]
    region = "Other"
    for div in soup.select("section#place div"):
        m = re.fullmatch(r"(Central|North East|East|North|West|Other) Region", div.get_text(strip=True))
        if m:
            region = m[1]
            break
    divs = [div.get_text(" ", strip=True) for div in soup.select("section#place div")]
    postal = next((x for x in divs if re.fullmatch(r"\d{6}", x)), "")
    if region == "Other" and postal:
        region = region_from_postal(postal)
    d["region"] = region
    d["address"] = next((x for x in divs if len(x) > 8 and not re.fullmatch(r"\d{6}", x)
                         and not x.endswith("Region")), "")[:120]
    period = soup.select(".entryPeriod time")
    if len(period) >= 2:
        d["reg_open"], d["reg_close"] = period[0].get_text(strip=True), period[1].get_text(strip=True)
    lot = soup.select_one(".lotterySchedule time")
    d["lottery"] = lot.get_text(strip=True) if lot else None
    d["deck_reg"] = cell("Deck Registration")
    d["deck_due"] = cell("Deck Submission Deadline")
    d["fee"] = cell("Registration Fee")
    d["capacity"] = cell("Capacity")
    d["other"] = cell("Other")
    shop = soup.select_one("#host .name")
    d["store"] = shop.get_text(strip=True) if shop else ""
    return d


# ---------- shop timing notes ----------
_T = r"\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|nn|noon|hrs?|h)?(?![\d])|\d{4}\s*(?:hrs?)?(?![\d])"
_RANGE = re.compile(rf"(?<![\d$])(~?\s*(?:{_T}))(?:\s*(?:-|–|to|till|until)\s*(~?\s*(?:{_T})))?(\s*onwards)?", re.I)
_SPLIT = re.compile(r"(?<=[a-z0-9)])\.\s+(?=[A-Z0-9])|(?<!/)(?=\b(?:Elected|Selected|Pre-?registered|Walk[\s-]*in|Event\s+(?:estimated\s+)?start|Tournament\s+(?:start|running)|"
                    r"Round\s*1|Balloting|Check[\s-]*in\s+timing|Pay\s+Online|Online\s+payment|Expected\s+rounds|Join\s+our|For\s+more|"
                    r"Entry:|Participation|Top\s+\d|Venue)\b)", re.I)


def _clock(t, ref_pm=None):
    t = t.strip().lower().lstrip("~").strip()
    m = re.fullmatch(r"(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm|nn|noon|hrs?|h)?", t) or re.fullmatch(r"(\d{2})(\d{2})\s*(hrs?)?", t)
    if not m:
        return None
    h, mi, suf = int(m[1]), int(m[2] or 0), (m[3] or "")
    if h > 23 or mi > 59:
        return None
    if suf in ("nn", "noon"):
        suf = "pm"
    if suf == "pm" and h < 12:
        h += 12
    elif suf == "am" and h == 12:
        h = 0
    elif suf in ("", "hrs", "hr", "h") and h < 12 and ref_pm:
        h += 12
    if suf == "" and not m[2] and len(m[1]) <= 2 and not ref_pm and h < 8:
        h += 12  # "2" with no am/pm in an afternoon event
    ap = "am" if h < 12 else "pm"
    h12 = h % 12 or 12
    return f"{h12}:{mi:02d}{ap}" if mi else f"{h12}{ap}"


def _ranges(seg, start_hour):
    out = []
    for m in _RANGE.finditer(seg):
        raw = m.group(0)
        if re.fullmatch(r"\s*\d{1,2}\s*", raw) and not re.search(r"(am|pm|hrs?|[:.])", raw, re.I):
            continue  # bare numbers like "9-10 Swiss rounds"
        if re.search(r"\d+\s*hrs?\b", raw, re.I) and not re.search(r"\d{3,4}\s*hrs?", raw, re.I) and not re.search(r"[:.]", raw):
            continue  # durations like "4hrs"
        pm = start_hour is not None and start_hour >= 12
        a = _clock(m.group(1), pm)
        b = _clock(m.group(2), pm) if m.group(2) else None
        if not a:
            continue
        txt = a + (f"–{b}" if b else "") + (" onwards" if m.group(3) else "")
        if txt not in out:
            out.append(txt)
    return out


def extract_timings(other, start_hour=None):
    """Shop notes -> {'checkin': [...], 'walkin': [...], 'start': [...], 'notes': [...]} (display strings)."""
    if not other:
        return {}
    text = re.sub(r"https?://\S+|linktr\.ee/\S+|chat\.whatsapp\S*", " ", other)
    text = re.sub(r"onwards\s+(till|until|to)", r"\1", text, flags=re.I)
    text = re.sub(r"Walk\s*-\s*in", "Walk-in", text, flags=re.I)
    res = {"checkin": [], "walkin": [], "start": [], "notes": []}
    for seg in [s.strip(" .,/") for s in _SPLIT.split(text) if s and s.strip(" .,/")]:
        low = seg.lower()
        if re.match(r"(pay online|online payment|join our|for more|entry:|participation|top \d|venue|expected rounds)", low):
            continue
        times = _ranges(seg, start_hour)
        sub = ""
        if "walk" in low:
            if "registration" in low:
                sub = "registration "
            elif "queue" in low:
                sub = "queue number from "
            elif "check" in low:
                sub = "check-in "
        if re.match(r"check[\s-]*in timing", low):
            res["notes"].append(seg[:140])
            continue
        if not times:
            continue
        est = " (est.)" if re.search(r"estimat|~", low) else ""
        if re.search(r"\blate\b", low):
            continue
        if re.search(r"closure|closes|close at", low):
            res["notes"].append(f"Check-in closes {times[0]}")
            continue
        if "start of ballot" in low or re.match(r"ballot", low):
            res["notes"].append(f"Walk-in ballot {times[0]}")
            continue
        if re.search(r"\bstart", low) or re.match(r"tournament running time", low):
            res["start"].append(times[0] + est)
        elif "walk" in low and re.search(r"elected|selected", low):
            res["checkin"].append(", ".join(times))
            res["walkin"].append(", ".join(times))
        elif "walk" in low:
            res["walkin"].append(sub + ", ".join(times))
        elif re.search(r"elected|selected|pre-?reg|report", low):
            res["checkin"].append(", ".join(times))
        elif re.search(r"ballot|closure", low):
            res["notes"].append(f"{'Ballot' if 'ballot' in low else 'Check-in closes'} {times[0]}")
    return {k: v for k, v in res.items() if v}


SHOW_TIMINGS = os.environ.get("SHOW_TIMINGS", "0") == "1"


def nice(datestr):
    """'12.16.2026 21:00' -> 'Wed 16 Dec, 9:00pm'."""
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{2}):(\d{2}))?", datestr or "")
    if not m:
        return datestr
    t = dt.datetime(int(m[3]), int(m[1]), int(m[2]), int(m[4] or 0), int(m[5] or 0))
    out = t.strftime("%a %-d %b")
    if m[4]:
        out += ", " + t.strftime("%-I:%M%p").lower()
    return out


def deadline_text(datestr):
    """'02.20.2027 00:00' -> 'Fri 19 Feb, 11:59pm' (a 00:00 deadline means the end of the day before)."""
    t = sg_dt(datestr)
    if not t:
        return datestr
    if t.hour == 0 and t.minute == 0:
        t -= dt.timedelta(minutes=1)
    return t.strftime("%a %-d %b, ") + t.strftime("%-I:%M%p").lower()


def league_of(title):
    labels = dict(LEAGUES)
    if re.search(r"3v3|3 vs 3|Showdown|Team Battle", title, re.I):
        return labels["3v3"]
    if re.search(r"Build\s*(&|and)\s*Battle", title, re.I):
        return labels["Build"]
    for key, label in LEAGUES:
        if key.lower() in title.lower():
            return label
    return "📌 Other"


def event_line(e):
    d = e["d"]
    when = d.get("start")
    head = (when.strftime("%a %-d %b, ") + when.strftime("%-I:%M%p").lower()) if when else "Date TBC"
    sub = re.sub(r"^\d{4}-\d{2}\s+Singapore\s+", "", e["title"])
    m = re.search(r"(All Ages|Masters|Senior|Junior) Division", sub)
    division = f" ({m[1]})" if m else ""
    store = html.escape(d.get("store") or e["store"] or "TBC", quote=False)
    lines = [f"🗓 <b>{html.escape(head)}</b>{division}", f"🏪 {store}"]
    if d.get("address"):
        lines.append(f"📍 {html.escape(d['address'], quote=False)}")
    if SHOW_TIMINGS:
        tm = extract_timings(d.get("other", ""), when.hour if when else None)
        if tm.get("checkin"):
            lines.append("⏱ Check-in (elected): " + html.escape("; ".join(tm["checkin"])))
        if tm.get("walkin"):
            lines.append("🚶 Walk-in: " + html.escape("; ".join(tm["walkin"])))
        if tm.get("start"):
            lines.append("▶️ Start (per shop): " + html.escape("; ".join(tm["start"])))
        if tm.get("notes"):
            lines.append("ℹ️ " + html.escape(" · ".join(tm["notes"])))
    lot = sg_dt(d.get("lottery"))
    lottery_done = d.get("status") == "Lottery results out" or bool(lot and dt.datetime.now(SGT) >= lot)
    if not lottery_done:  # once the lottery is out, the post is just about the event itself
        if d.get("status"):
            lines.append(f"📌 Registration: <b>{html.escape(d['status'])}</b>")
        if d.get("reg_open"):
            lines.append(f"📝 Reg opens {nice(d['reg_open'])}")
        if d.get("reg_close"):
            lines.append(f"⏰ Reg closes {nice(d['reg_close'])}")
        if d.get("lottery"):
            lines.append(f"🎲 Lottery results {nice(d['lottery'])}")
    dr = d.get("deck_reg")
    if d.get("deck_due") and re.match(r"\d{2}\.", d["deck_due"]):
        lines.append(f"🗂 Deck list due <b>{deadline_text(d['deck_due'])}</b>")
    elif dr and dr.lower() not in ("no need", "-", ""):
        lines.append(f"🗂 Deck list due {nice(dr)}" if re.match(r"\d{2}\.", dr) else "🗂 Deck list required")
    extra = []
    cap = re.sub(r"\s*people\s*$", "", (d.get("capacity") or "").strip(), flags=re.I)
    if cap and cap not in ("-", "0"):
        extra.append(f"👥 {html.escape(cap, quote=False)} players" if cap.isdigit() else f"👥 {html.escape(cap, quote=False)}")
    fee = (d.get("fee") or "").strip()
    if fee:
        if re.match(r"^\d", fee):
            fee = "SGD" + fee
        extra.append("💵 " + html.escape(fee, quote=False))
    if extra:
        lines.append("   ".join(extra))
    link_text = "Event page" if lottery_done else "Register here"
    lines.append(f'🔗 <a href="{SG}/event-search/{e["id"]}/">{link_text}</a>')
    return "\n".join(lines)


def post_events(events, header):
    by_league = {}
    for e in events:
        by_league.setdefault(league_of(e["title"]), []).append(e)
    blocks = []
    order = [label for _, label in LEAGUES] + ["📌 Other"]
    for label in order:
        evs = by_league.get(label)
        if not evs:
            continue
        lines = [f"━━━━━━━━━━━━━━\n<b>{html.escape(label, quote=False)}</b>"]
        for region in REGIONS:
            reg = sorted([e for e in evs if e["d"].get("region") == region],
                         key=lambda e: e["d"].get("start") or dt.datetime.max)
            if not reg:
                continue
            lines.append(f"\n📍 <b><i>{region if region != 'Other' else 'Other / venue TBC'}</i></b>")
            lines += ["\n" + event_line(e) for e in reg]
        blocks.append("\n".join(lines))
    send_chunks(header, blocks)


def sg_dt(s):
    """'12.16.2026 21:00' or '10.29.2026' -> aware SGT datetime."""
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})(?:\s+(\d{2}):(\d{2}))?", s or "")
    if not m:
        return None
    return dt.datetime(int(m[3]), int(m[1]), int(m[2]), int(m[4] or 0), int(m[5] or 0), tzinfo=SGT)


STAGES = ["Not open yet", "Open", "Closed", "Lottery results out"]


def reg_status(d, now=None):
    now = now or dt.datetime.now(SGT)
    o, c, lot = sg_dt(d.get("reg_open")), sg_dt(d.get("reg_close")), sg_dt(d.get("lottery"))
    if not c:
        return "Details out, dates TBA"
    if o and now < o:
        return "Not open yet"
    if now <= c:
        return "Open"
    if lot and now >= lot:
        return "Lottery results out"
    return "Closed"


def snap_of(d):
    return {k: d.get(k) or "" for k in ("reg_open", "reg_close", "lottery", "capacity", "fee", "deck_reg")} | {
        "status": d.get("status", ""), "start": d["start"].isoformat() if d.get("start") else "",
        "reminded": d.get("reminded", ""), "deck_due": d.get("deck_due") or "",
        "deck_reminded": d.get("deck_reminded") or []}


REMIND_FROM_HOUR = 8  # "happening today" reminder goes out on the first run from 8am SGT on the event day


def run_events(state, post_all=False):
    known = state["events"]
    baseline = isinstance(known, list)  # older state format: ids only, so record without alerting
    if baseline:
        known = {i: None for i in known}
    tracked = [e for e in list_events() if TRACK.search(e["title"])]
    print(f"tracked league/B&B/3v3 events: {len(tracked)}")
    for e in tracked:
        e["d"] = event_details(e["id"])
        old = known.get(e["id"]) or {}
        # The site drops the registration dates once an event is near or under way: that is not a date change,
        # so keep the dates already known instead of treating the blanks as an update.
        if not any(e["d"].get(k) for k in ("reg_open", "reg_close", "lottery")):
            for k in ("reg_open", "reg_close", "lottery"):
                if old.get(k):
                    e["d"][k] = old[k]
        e["d"]["reminded"] = old.get("reminded", "")
        e["d"]["deck_reminded"] = list(old.get("deck_reminded") or [])
        e["d"]["status"] = reg_status(e["d"])
    if post_all:
        post_events(tracked, "📅 <b>Upcoming SG league events</b>")
    else:
        buckets = {k: [] for k in ("deck_2d", "deck_6h", "today", "new", "dates_new", "dates_upd", "Open", "Closed", "Lottery results out", "other")}
        now = dt.datetime.now(SGT).replace(tzinfo=None)
        today = now.date().isoformat()
        for e in tracked:
            start = e["d"].get("start")
            if (start and start.date() == now.date() and now.hour >= REMIND_FROM_HOUR and now < start
                    and e["id"] in known and e["d"].get("reminded") != today):
                buckets["today"].append(e)
                e["d"]["reminded"] = today
        # deck list reminders: ~2 days and ~6 hours before the submission deadline (once each)
        now_aware = dt.datetime.now(SGT)
        for e in tracked:
            due = sg_dt(e["d"].get("deck_due"))
            if not due or e["id"] not in known or due <= now_aware:
                continue
            left = due - now_aware
            sent = e["d"]["deck_reminded"]
            if left <= dt.timedelta(hours=6) and "6h" not in sent:
                buckets["deck_6h"].append(e)
                sent += [x for x in ("2d", "6h") if x not in sent]
            elif left <= dt.timedelta(days=2) and "2d" not in sent:
                buckets["deck_2d"].append(e)
                sent.append("2d")
        for e in tracked:
            snap = snap_of(e["d"])
            if e["id"] not in known:
                buckets["new"].append(e)
                continue
            old = known.get(e["id"])
            if old is None:
                continue  # baseline: first run with the new state format
            if not old.get("reg_close") and snap["reg_close"]:
                buckets["dates_new"].append(e)
            elif any(old.get(k) != snap[k] for k in ("reg_open", "reg_close", "lottery")):
                buckets["dates_upd"].append(e)
            elif any(old.get(k) != snap[k] for k in ("capacity", "fee", "deck_reg", "start")):
                buckets["other"].append(e)
            # status transitions: alert every stage passed since last run (lottery can follow close at once)
            o_st, n_st = old.get("status"), snap["status"]
            if o_st != n_st and n_st in STAGES:
                start_i = STAGES.index(o_st) + 1 if o_st in STAGES else STAGES.index(n_st)
                for stage in STAGES[start_i:STAGES.index(n_st) + 1]:
                    if stage in buckets:
                        buckets[stage].append(e)
        deck_how = "Submit it on the Trainers Website: My Page → Currently Registered Events (selected players only)."
        heads = [
            ("deck_6h", f"🚨 <b><u>DECK LIST DUE IN A FEW HOURS</u></b>\n{deck_how}"),
            ("deck_2d", f"🗂 <b><u>DECK LIST DUE IN 2 DAYS</u></b>\n{deck_how}"),
            ("today", "⏰ <b><u>REMINDER – HAPPENING TODAY</u></b>"),
            ("new", "🆕 <b><u>EVENT DETAILS ANNOUNCED</u></b>"),
            ("dates_new", "🗓 <b><u>REGISTRATION DATES ANNOUNCED</u></b>"),
            ("dates_upd", "🗓 <b><u>REGISTRATION DATES UPDATED</u></b>"),
            ("Open", "✅ <b><u>REGISTRATION NOW OPEN</u></b>"),
            ("Closed", "🔒 <b><u>REGISTRATION CLOSED</u></b>"),
            ("Lottery results out", "🎲 <b><u>LOTTERY RESULTS OUT</u></b>\nCheck your result on the Trainers Website (My Page)."),
            ("other", "🔔 <b>Event details updated</b> (capacity, fee or date)"),
        ]
        for key, head in heads:
            if buckets[key]:
                print(f"alert {key}: {[x['id'] for x in buckets[key]]}")
                post_events(buckets[key], head)
    state["events"] = {e["id"]: snap_of(e["d"]) for e in tracked}


def fetch_tracked(state):
    """Current tracked events with details and status, keeping registration dates the site has dropped."""
    known = state["events"] if isinstance(state["events"], dict) else {}
    tracked = [e for e in list_events() if TRACK.search(e["title"])]
    for e in tracked:
        e["d"] = event_details(e["id"])
        old = known.get(e["id"]) or {}
        if not any(e["d"].get(k) for k in ("reg_open", "reg_close", "lottery")):
            for k in ("reg_open", "reg_close", "lottery"):
                if old.get(k):
                    e["d"][k] = old[k]
        e["d"]["status"] = reg_status(e["d"])
    return tracked


def run_announce(state):
    """One-off: tell the group about the new timing lines and repost every upcoming event with them.
    Alert state is left alone."""
    now = dt.datetime.now(SGT).replace(tzinfo=None)
    upcoming = [e for e in fetch_tracked(state) if e["d"].get("start") and e["d"]["start"] >= now]
    send("📣 <b>NEW: CHECK-IN, WALK-IN AND START TIMES</b>\n\n"
         "League posts here now also show each shop's <b>elected check-in</b>, <b>walk-in</b> and "
         "<b>start</b> times, taken from the shop's notes on the official Pokémon TCG Asia event page.\n\n"
         "Here's every upcoming event again with its timings. Shops can change these, so check the event page "
         "or the shop's chat before you go.")
    post_events(upcoming, "📅 <b>All upcoming SG league events (with timings)</b>")


def run_today(state):
    """Reminder of today's events (with timings), marking them reminded so the 8am reminder isn't repeated."""
    now = dt.datetime.now(SGT).replace(tzinfo=None)
    todays = [e for e in fetch_tracked(state) if e["d"].get("start") and e["d"]["start"].date() == now.date() and e["d"]["start"] > now]
    print(f"today's upcoming events: {[e['id'] for e in todays]}")
    if todays:
        post_events(todays, "⏰ <b><u>REMINDER – HAPPENING TODAY</u></b>")
        if isinstance(state["events"], dict):
            for e in todays:
                if e["id"] in state["events"]:
                    state["events"][e["id"]]["reminded"] = now.date().isoformat()


def run_weekly(state):
    """Friday roundup of every tracked event next Mon-Sun. Leaves the alert state alone so the
    15-minute checks still announce every change."""
    today = dt.datetime.now(SGT).date()
    mon = today + dt.timedelta(days=(7 - today.weekday()) % 7 or 7)
    sun = mon + dt.timedelta(days=6)
    week = mon.isoformat()
    if state.get("weekly_last") == week:
        print(f"weekly roundup for {week} already sent")
        return
    known = state["events"] if isinstance(state["events"], dict) else {}
    tracked = [e for e in list_events() if TRACK.search(e["title"])]
    nxt = []
    for e in tracked:
        e["d"] = event_details(e["id"])
        old = known.get(e["id"]) or {}
        if not any(e["d"].get(k) for k in ("reg_open", "reg_close", "lottery")):
            for k in ("reg_open", "reg_close", "lottery"):
                if old.get(k):
                    e["d"][k] = old[k]
        e["d"]["status"] = reg_status(e["d"])
        start = e["d"].get("start")
        if start and mon <= start.date() <= sun:
            nxt.append(e)
    span = f"{mon.strftime('%a %-d %b')} – {sun.strftime('%a %-d %b')}"
    print(f"next week {span}: {len(nxt)} events")
    header = f"📅 <b><u>NEXT WEEK'S LEAGUE EVENTS</u></b>\n🗓 {span}"
    if nxt:
        post_events(nxt, header)
    else:
        send(f"{header}\n\nNo GBL, UBL, PBL, MBL, Build &amp; Battle or 3v3 events are listed for next week yet. "
             f"New events will still be posted here as soon as they're announced.")
    state["weekly_last"] = week


# ---------- news ----------

def list_news():
    soup = BeautifulSoup(get(f"{SG}/info/"), "html.parser")
    out = []
    for a in soup.select("a.info-column-item"):
        href = a.get("href", "")
        title_el = a.select_one(".info-column-item-title")
        title = title_el.get_text(" ", strip=True) if title_el else a.get_text(" ", strip=True)
        if href and title and "/sg/" in href and href not in {n["url"] for n in out}:
            out.append({"url": href, "title": title})
    print(f"news listed: {len(out)}")
    return out


def run_news(state):
    seen = set(state["news"])
    for n in list_news():
        if n["url"] in seen:
            continue
        if NEWS_TRACK.search(n["title"]):
            send(f"📢 <b>{html.escape(n['title'])}</b>\n<a href=\"{n['url']}\">Read more</a>")
        state["news"].append(n["url"])


def main():
    state = load_state()
    print(f"mode={MODE} dry={DRY}")
    if MODE == "seed":
        state["events"] = sorted({e["id"] for e in list_events() if TRACK.search(e["title"])})  # baseline next run
        state["news"] = [n["url"] for n in list_news()]
        print(f"seeded {len(state['events'])} events, {len(state['news'])} news")
    elif MODE == "weekly":
        run_weekly(state)
    elif MODE == "announce":
        run_announce(state)
    elif MODE == "today":
        run_today(state)
    elif MODE == "digest":
        run_events(state, post_all=True)
        state["news"] = sorted(set(state["news"]) | {n["url"] for n in list_news()})
    else:
        run_events(state)
        run_news(state)
    if MODE == "seed" and not DRY:
        save_state(state)
        return
    if DRY:
        PREVIEW.parent.mkdir(parents=True, exist_ok=True)
        PREVIEW.write_text("\n\n=====\n\n".join(_preview) or "(nothing new to post)\n")
    else:
        save_state(state)


if __name__ == "__main__":
    main()
