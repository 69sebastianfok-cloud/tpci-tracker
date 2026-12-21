"""Korea tracker: 2027 Korean League seasons and the Final Season (Korean national championship).

Sources (official Pokemon Korea sites):
  * https://www.pokemonkorea.co.kr/koreanleague_2027 and its season pages (menuNNN),
    which give the venue, dates, booking window (예약 일정), fee (참가 조건) and, when
    published, capacity and lottery details
  * https://pokemoncard.co.kr/news for Korean League announcements

The official season schedule is an image, so the upcoming seasons are seeded from it
(Season 3 Gwangju, Season 4 Daegu, Final Season Seoul) and replaced by the real page
details once each season page goes up.

MODE: check (default) | digest (post the forecast) | seed. DRY_RUN=1 prints.
"""
import datetime as dt
import html
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

LEAGUE = "https://www.pokemonkorea.co.kr/koreanleague_2027"
NEWS = "https://pokemoncard.co.kr/news"
TOKEN = os.environ.get("LEAGUE_BOT_TOKEN", "")
CHAT_ID = os.environ.get("KOREA_CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("KOREA_THREAD_ID", "23583")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN
MODE = os.environ.get("MODE", "check")
STATE = Path("state/korea.json")
FROM_DATE = dt.date(2026, 12, 26)
KST = dt.timezone(dt.timedelta(hours=9))
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124 Safari/537.36", "Accept-Language": "ko,en;q=0.8"}

# Upcoming seasons from the official schedule graphic (dates not yet announced).
FORECAST = [
    {"key": "kl2027-s3", "name": "Korean League 2027 Season 3", "name_ko": "2027 코리안리그 시즌3",
     "label": "시즌3", "city": "광주", "est_date": "~Sat 20 – Sun 21 Feb 2027 (est.)",
     "est_news": "~late Jan 2027; bookings likely open ~3–4 weeks before the event for ~10 days"},
    {"key": "kl2027-s4", "name": "Korean League 2027 Season 4", "name_ko": "2027 코리안리그 시즌4",
     "label": "시즌4", "city": "대구", "est_date": "~mid April 2027, e.g. 17–18 Apr (est.)",
     "est_news": "~mid/late Mar 2027; bookings likely open ~3–4 weeks before the event"},
    {"key": "kl2027-final", "name": "Korean League 2027 Final Season (National Championship)",
     "name_ko": "2027 코리안리그 파이널 시즌", "label": "파이널", "city": "서울",
     "est_date": "~late May 2027, e.g. 22–23 May (est.; 2026 final was 24–25 May)",
     "est_news": "~late Apr – early May 2027 (2026 final was announced ~2 weeks before)"},
]
# city -> (English, flight hub, ground leg)
PLACES = {
    "서울": ("Seoul", "Seoul", None),
    "광주": ("Gwangju", "Seoul", ("KTX Seoul (Yongsan) ⇄ Gwangju-Songjeong", 94000, "about 2 h each way")),
    "대구": ("Daegu", "Seoul", ("KTX Seoul ⇄ Dongdaegu", 87000, "about 2 h each way")),
    "부산": ("Busan", "Busan", None),
    "인천": ("Incheon", "Seoul", None),
    "고양": ("Goyang (KINTEX)", "Seoul", None),
    "대전": ("Daejeon", "Seoul", ("KTX Seoul ⇄ Daejeon", 47000, "about 1 h each way")),
    "제주": ("Jeju", "Jeju", None),
}
VENUE_CITY = {"코엑스": "서울", "COEX": "서울", "벡스코": "부산", "BEXCO": "부산", "킨텍스": "고양",
              "KINTEX": "고양", "김대중컨벤션": "광주", "엑스코": "대구", "EXCO": "대구", "aT센터": "서울"}
VENUE_EN = [("코엑스 마곡", "COEX Magok, Seoul"), ("코엑스", "COEX, Seoul"), ("벡스코", "BEXCO, Busan"),
            ("킨텍스", "KINTEX, Goyang"), ("김대중컨벤션", "Kimdaejung Convention Center, Gwangju"),
            ("엑스코", "EXCO, Daegu"), ("aT센터", "aT Center, Seoul")]
FLIGHTS = {"Seoul": (450, 800), "Busan": (400, 750), "Jeju": (500, 900)}
KRW_PER_SGD = 1050  # rough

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


# ---------- official pages ----------

def season_pages():
    """{label: url} for season tabs on the league site, e.g. {'시즌2': .../menu840}."""
    soup = BeautifulSoup(get(LEAGUE), "html.parser")
    out = {}
    for a in soup.select("a[href*='koreanleague_2027/menu']"):
        t = a.get_text(" ", strip=True)
        if "결과" in t or not re.search(r"시즌|파이널", t):
            continue
        out.setdefault(t, urljoin(LEAGUE, a["href"]))
    print(f"season pages: {out}")
    return out


def kdate(s, year_hint=None):
    """'2026년 12월 19일(토)' or '11월 26일(목) 18시' or '23시 59분' -> aware KST datetime."""
    m = re.search(r"(?:(\d{4})년\s*)?(\d{1,2})월\s*(\d{1,2})일[^\d시]*(?:(\d{1,2})시(?:\s*(\d{1,2})분)?|(\d{1,2}):(\d{2}))?",
                  s or "")
    if not m:
        return None
    y = int(m[1]) if m[1] else (year_hint or dt.date.today().year)
    hh = int(m[4] or m[6] or 0)
    mm = int(m[5] or m[7] or 0)
    try:
        return dt.datetime(y, int(m[2]), int(m[3]), hh, mm, tzinfo=KST)
    except ValueError:
        return None


def section(lines, label, stop_labels):
    """Lines after a table label until the next known label."""
    for i, l in enumerate(lines):
        if l == label:
            out = []
            for nxt in lines[i + 1:i + 12]:
                if nxt in stop_labels:
                    break
                out.append(nxt)
            return out
    return []


LABELS = {"부문", "일정", "장소", "참가 방법", "참가 조건", "레귤레이션", "대회 형식", "덱 레시피", "준비물",
          "서브 이벤트", "참가 선물", "우승 경품", "유의 사항", "참가 인원", "모집 인원", "정원", "추첨 발표",
          "당첨자 발표", "참가비"}


def season_details(url):
    soup = BeautifulSoup(get(url), "html.parser")
    lines = [l.strip() for l in soup.get_text("\n").split("\n") if l.strip()]
    text = "\n".join(lines)
    d = {"url": url}
    days = re.findall(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일", text)
    dates = sorted({dt.date(int(y), int(m), int(dd)) for y, m, dd in days})
    if dates:
        d["start"], d["end"] = dates[0].isoformat(), dates[-1].isoformat()
    venue = section(lines, "장소", LABELS)
    d["venue"] = venue[0] if venue else ""
    how = " ".join(section(lines, "참가 방법", LABELS))
    m = re.search(r"(?:예약|접수|신청)\s*일정\s*[:：]?\s*(.+?)\s*~\s*(.+?)(?:\s*당일|$)", how)
    if m:
        d["entry_from"], d["entry_to"] = m[1].strip(), m[2].strip()
    d["first_come"] = "선착순" in how
    m = re.search(r"(?:추첨|당첨자?)\s*(?:결과)?\s*발표\s*[:：]?\s*([^\n]+?)(?:$|\s{2})", how)
    if m:
        d["lottery"] = m[1].strip()
    fee = section(lines, "참가 조건", LABELS) or section(lines, "참가비", LABELS)
    d["fee"] = fee[0] if fee else ""
    cap = (section(lines, "참가 인원", LABELS) or section(lines, "모집 인원", LABELS) or section(lines, "정원", LABELS))
    if not cap:
        cap = re.findall(r"(?:주니어|시니어|마스터)[^\n]{0,15}?(\d[\d,]*)\s*명", how)
        cap = [f"{c}명" for c in cap]
    m = re.search(r"(?:선착순|최대|총)\s*(\d[\d,]*)\s*명", how)
    if not cap and m:
        cap = [m[0]]
    d["capacity"] = " · ".join(cap)[:200]
    return d


def news_items():
    soup = BeautifulSoup(get(NEWS), "html.parser")
    out = []
    for a in soup.select("a[href*='news?id=']"):
        h = a.select_one("h3")
        title = h.get_text(" ", strip=True) if h else a.get_text(" ", strip=True)
        out.append({"url": urljoin(NEWS, a["href"]), "title": title})
    return out


# ---------- status / formatting ----------

def year_of(ev):
    return int((ev.get("start") or "2027")[:4])


def entry_times(ev):
    y = year_of(ev)
    f, t = kdate(ev.get("entry_from"), y), kdate(ev.get("entry_to"), y)
    start = dt.date.fromisoformat(ev["start"]) if ev.get("start") else None
    if f and start and f.date() > start:
        f = f.replace(year=f.year - 1)
    if t and start and t.date() > start:
        t = t.replace(year=t.year - 1)
    if t and re.match(r"^\s*\d{1,2}시", ev.get("entry_to") or "") and f:  # '~ 23시 59분' same day
        hh = re.findall(r"\d+", ev["entry_to"])
        t = f.replace(hour=int(hh[0]), minute=int(hh[1]) if len(hh) > 1 else 0)
    lot = kdate(ev.get("lottery"), t.year if t else y)
    return f, t, lot


def status(ev, now=None):
    now = now or dt.datetime.now(KST)
    if not ev.get("url"):
        return "Details not announced yet"
    f, t, lot = entry_times(ev)
    if not t:
        return "Details out, entry dates TBA"
    if f and now < f:
        return "Not open yet"
    if now <= t:
        return "Open"
    if lot and now >= lot:
        return "Lottery results out"
    return "Closed"


def fmt(x):
    out = x.strftime("%a %-d %b %Y")
    if x.hour or x.minute:
        out += ", " + x.strftime("%-I:%M%p").lower()
    return out + " KST"


def date_range(ev):
    if not ev.get("start"):
        return f"Date TBA · expected {ev['est_date']}" if ev.get("est_date") else "Date TBA"
    s, e = dt.date.fromisoformat(ev["start"]), dt.date.fromisoformat(ev["end"])
    if s == e:
        return s.strftime("%a %-d %b %Y")
    if s.month == e.month:
        return f"{s.strftime('%a %-d')} – {e.strftime('%a %-d %b %Y')}"
    return f"{s.strftime('%a %-d %b')} – {e.strftime('%a %-d %b %Y')}"


def place_of(ev):
    city = ev.get("city", "")
    for k, c in VENUE_CITY.items():
        if k in (ev.get("venue") or ""):
            city = c
    for k, c in PLACES.items():
        if k in (ev.get("venue") or ""):
            city = k
    return PLACES.get(city)


def travel_block(ev):
    info = place_of(ev)
    if not info:
        return "✈️ Getting there: fly SIN ⇄ Seoul ~SGD 450–800 return (venue TBA)"
    en, hub, ground = info
    lo, hi = FLIGHTS[hub]
    lines = ["✈️ <b>Getting there from Singapore</b>", f"• Fly SIN ⇄ {hub}: ~SGD {lo:,}–{hi:,} return (economy)"]
    if ground:
        label, krw, dur = ground
        lines.append(f"• {label}: ~₩{krw:,} return (~SGD {round(krw / KRW_PER_SGD, -1):,.0f}), {dur}")
    if en == "Daegu":
        lines.append("• Alt: fly SIN ⇄ Busan ~SGD 400–750, then KTX Busan ⇄ Dongdaegu ~₩34,000 return")
    if ev.get("start"):
        s, e = dt.date.fromisoformat(ev["start"]), dt.date.fromisoformat(ev["end"])
        o1, o2 = s - dt.timedelta(days=2), s - dt.timedelta(days=1)
        b1, b2 = e + dt.timedelta(days=1), e + dt.timedelta(days=2)
        span = lambda a, b: (f"{a.day}–{b.strftime('%-d %b')}" if a.month == b.month
                             else f"{a.strftime('%-d %b')}–{b.strftime('%-d %b')}")
        lines.append(f"• Fly out {span(o1, o2)} · Return {span(b1, b2)}")
    lines.append("<i>Assumes arriving 1–2 days before player check-in and flying home 1–2 days after "
                 "the event. Rough typical fares, not live prices.</i>")
    return "\n".join(lines)


def card(ev, st):
    info = place_of(ev)
    venue = ev.get("venue") or ""
    v_en = next((e for k, e in VENUE_EN if k in venue), "")
    where = (f"{v_en} ({venue})" if v_en else venue) or (info[0] + " (venue TBA)" if info else "TBA")
    lines = [f"🇰🇷 <b>{esc(ev['name'])}</b>", f"<i>{esc(ev['name_ko'])}</i>", "", f"📅 {date_range(ev)}",
             f"📍 {esc(where)}", "",
             f"📝 Registration: <b>{esc(st)}</b>"]
    f, t, lot = entry_times(ev)
    if not ev.get("url") and ev.get("est_news"):
        lines.append(f"📰 Details expected: {esc(ev['est_news'])}")
    if f:
        lines.append(f"🗓 Entry opens: {fmt(f)}")
    if t:
        lines.append(f"⏰ Entry closes: {fmt(t)}")
    if ev.get("url") and ev.get("first_come") and not lot:
        lines.append("🎲 Entry: first come, first served")
    else:
        lines.append(f"🎲 Lottery results: {fmt(lot) if lot else 'TBA'}")
    lines.append(f"👥 Capacity: {esc(ev.get('capacity')) if ev.get('capacity') else 'TBA'}")
    if ev.get("fee"):
        lines.append(f"💵 Entry fee: {'Free' if ev['fee'].strip() == '무료' else esc(ev['fee'])}")
    lines.append("⚠️ <b>Only Korean nationals or players with a Korean ARC (Alien Registration Card) can apply.</b>")
    lines.append("")
    lines.append(travel_block(ev))
    lines.append("")
    lines.append(f'🔗 <a href="{ev.get("url") or LEAGUE}">Official Korean League page</a>')
    return "\n".join(lines)


ALERTS = {"Open": ("✅", "REGISTRATION NOW OPEN"), "Closed": ("🔒", "REGISTRATION CLOSED"),
          "Lottery results out": ("🎲", "LOTTERY RESULTS OUT"),
          "Details out, entry dates TBA": ("🆕", "EVENT DETAILS ANNOUNCED"),
          "Not open yet": ("🗓", "REGISTRATION DATES ANNOUNCED")}
STAGES = ["Not open yet", "Open", "Closed", "Lottery results out"]


def main():
    state = json.loads(STATE.read_text()) if STATE.exists() else {"events": {}, "news": []}
    print(f"mode={MODE} dry={DRY}")
    pages = season_pages()
    evs = []
    for base in FORECAST:
        ev = dict(base)
        url = next((u for lbl, u in pages.items() if base["label"] in lbl.replace(" ", "")), None)
        if url:
            ev.update(season_details(url))
        if ev.get("start") and dt.date.fromisoformat(ev["start"]) < FROM_DATE:
            continue
        evs.append(ev)
    cards = []
    for ev in evs:
        st = status(ev)
        snap = {k: ev.get(k) or "" for k in ("url", "entry_from", "entry_to", "lottery", "capacity", "fee",
                                             "start", "venue")} | {"status": st}
        print(f"  {ev['key']}: {snap}")
        old = state["events"].get(ev["key"])
        if MODE == "digest":
            cards.append(card(ev, st))
        elif MODE == "check" and old is not None:
            o_st = old.get("status")
            if o_st != st:
                if not old.get("url") and ev.get("url"):
                    head = ALERTS.get(st, ("🆕", "EVENT DETAILS ANNOUNCED"))
                    if st in ("Open", "Closed", "Lottery results out"):
                        head = ("🆕", "EVENT DETAILS ANNOUNCED")
                    send(f"{head[0]} <b><u>{head[1]}</u></b>\n\n" + card(ev, st))
                if st in STAGES:
                    first = STAGES.index(o_st) + 1 if o_st in STAGES else STAGES.index(st)
                    for stage in STAGES[first:STAGES.index(st) + 1]:
                        icon, word = ALERTS[stage]
                        if stage == "Lottery results out":
                            send(f"{icon} <b><u>{word}</u></b>: {esc(ev['name'])}\n"
                                 f"Check your result on the official booking page.\n"
                                 f'🔗 <a href="{ev.get("url") or LEAGUE}">Official Korean League page</a>')
                        elif stage == "Not open yet" and old.get("url"):
                            send(f"{icon} <b><u>{word}</u></b>\n\n" + card(ev, st))
                        elif stage != "Not open yet":
                            send(f"{icon} <b><u>{word}</u></b>\n\n" + card(ev, st))
            else:
                changed = [k for k in ("entry_from", "entry_to", "lottery", "capacity", "fee", "start", "venue")
                           if (old.get(k) or "") != snap[k]]
                if changed:
                    dates = any(k in changed for k in ("entry_from", "entry_to", "lottery"))
                    send(("🗓 <b><u>REGISTRATION DATES UPDATED</u></b>" if dates else "🔔 <b>Event details updated</b>")
                         + "\n\n" + card(ev, st))
        elif MODE == "check":
            send("🆕 <b><u>EVENT DETAILS ANNOUNCED</u></b>\n\n" + card(ev, st))
        state["events"][ev["key"]] = snap
    seen = set(state.get("news", []))
    try:
        items = news_items()
        print(f"news items: {len(items)}")
        first_time = not seen  # first time the list loads: record quietly, alert only on later items
        for n in items:
            if n["url"] not in seen and MODE == "check" and not first_time and re.search(r"코리안\s*리그|파이널|한국\s*대표|챔피언십", n["title"]):
                send(f"📢 <b>Official news</b>\n{esc(n['title'])}\n🔗 <a href=\"{n['url']}\">Read on pokemoncard.co.kr</a>")
            seen.add(n["url"])
    except RuntimeError as e:
        print(f"news skipped: {e}")
    state["news"] = sorted(seen)
    if MODE == "digest" and cards:
        header = "🇰🇷 <b>Korea big events forecast 2027</b>\nKorean League &amp; Final Season (after 26 Dec)"
        msg = header
        for c in cards:
            if len(msg) + len(c) > 3800:
                send(msg)
                msg = header + " (cont.)"
            msg += "\n\n━━━━━━━━━━━━━━\n\n" + c
        send(msg)
    if not DRY:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
