"""Japan big-event tracker: Champions League 2027 and Pokemon Japan Championships 2027.

Sources (official Japanese site, pokemon-card.com):
  * the Championship Series portal's Champions League schedule (dates, venue, details link)
  * each event's info page and its linked outline (大会概要) page: entry window (受付期間),
    lottery results (抽選結果発表), capacity (定員数), entry fee (参加費)
  * the news list, for new Champions League / PJCS 2027 announcements

Posts to the Japan topic: a forecast of upcoming events, then alerts when details are
announced, registration opens or closes, lottery results are due, or details change.

MODE: check (default) | digest (post the forecast) | seed (record only). DRY_RUN=1 prints.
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

SITE = "https://www.pokemon-card.com"
PORTAL = f"{SITE}/event/championshipseries/?information=cl"
NEWS = f"{SITE}/info/"
TOKEN = os.environ.get("LEAGUE_BOT_TOKEN", "")
CHAT_ID = os.environ.get("JAPAN_CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("JAPAN_THREAD_ID", "14938")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN
MODE = os.environ.get("MODE", "check")
STATE = Path("state/japan.json")
FROM_DATE = dt.date(2026, 12, 26)
JST = dt.timezone(dt.timedelta(hours=9))
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124 Safari/537.36", "Accept-Language": "ja,en;q=0.8"}

# Prefecture / city -> (English name, nearest airport city, ground leg from that airport city)
PLACES = {
    "宮城": ("Miyagi (Sendai)", "Tokyo", ("Shinkansen Tokyo ⇄ Sendai", 23000, "about 1.5 h each way")),
    "仙台": ("Sendai", "Tokyo", ("Shinkansen Tokyo ⇄ Sendai", 23000, "about 1.5 h each way")),
    "大阪": ("Osaka", "Osaka", None),
    "愛知": ("Aichi (Nagoya)", "Nagoya", None),
    "名古屋": ("Nagoya", "Nagoya", None),
    "千葉": ("Chiba (Makuhari)", "Tokyo", None),
    "幕張": ("Chiba (Makuhari)", "Tokyo", None),
    "横浜": ("Yokohama", "Tokyo", None),
    "東京": ("Tokyo", "Tokyo", None),
    "福岡": ("Fukuoka", "Fukuoka", None),
    "北海道": ("Hokkaido (Sapporo)", "Sapporo", None),
    "札幌": ("Sapporo", "Sapporo", None),
    "広島": ("Hiroshima", "Osaka", ("Shinkansen Osaka ⇄ Hiroshima", 21000, "about 1.5 h each way")),
    "京都": ("Kyoto", "Osaka", ("Train Osaka ⇄ Kyoto", 1200, "about 30 min each way")),
    "神戸": ("Kobe", "Osaka", ("Train Osaka ⇄ Kobe", 900, "about 30 min each way")),
}
VENUES = {
    "夢メッセみやぎ": "Yume Messe Miyagi", "インテックス大阪": "INTEX Osaka", "Aichi Sky Expo": "Aichi Sky Expo",
    "幕張メッセ": "Makuhari Messe", "パシフィコ横浜": "Pacifico Yokohama", "東京ビッグサイト": "Tokyo Big Sight",
    "マリンメッセ福岡": "Marine Messe Fukuoka",
}
# Rough economy return fares from Singapore (SGD), not live prices.
FLIGHTS = {"Tokyo": (450, 800), "Osaka": (400, 750), "Nagoya": (450, 800), "Fukuoka": (450, 800),
           "Sapporo": (650, 1100)}
YEN_PER_SGD = 115  # rough

_preview = []


def get(url):
    for attempt in range(3):
        try:
            r = requests.get(url, headers=HEADERS, timeout=30)
            r.raise_for_status()
            r.encoding = r.apparent_encoding if r.encoding in (None, "ISO-8859-1") else r.encoding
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


def zen2han(s):
    return s.translate(str.maketrans("０１２３４５６７８９：（）～〜　", "0123456789:()~~ ")) if s else s


# ---------- schedule ----------

def parse_jp_dates(text):
    """'2027年2月12日(金)・13日(土)・14日(日)' -> (start, end)."""
    text = zen2han(text)
    m = re.search(r"(\d{4})年(\d{1,2})月(\d{1,2})日", text)
    if not m:
        return None, None
    y, mo, d = int(m[1]), int(m[2]), int(m[3])
    start = dt.date(y, mo, d)
    end = start
    for mm in re.finditer(r"(?:(\d{1,2})月)?(\d{1,2})日", text[m.end():]):
        mo2 = int(mm[1]) if mm[1] else end.month
        y2 = end.year + (1 if mo2 < end.month else 0)
        end = dt.date(y2, mo2, int(mm[2]))
    return start, end


def cl_schedule():
    soup = BeautifulSoup(get(PORTAL), "html.parser")
    out = []
    for ul in soup.select("ul.championshipseries_home_information_article_schedule"):
        items = ul.select("li.championshipseries_home_information_article_schedule_item")
        if not items or not any(i.select_one("[class$='_info_place']") for i in items):
            continue  # skip the City League seasons list
        for li in items:
            city = li.select_one("[class$='_info_title']").get_text(strip=True)
            date_txt = li.select_one("[class$='_info_date']").get_text(strip=True)
            place_el = li.select_one("[class$='_info_place']")
            venue = place_el.get_text(strip=True) if place_el else ""
            link = li.select_one("a[href]")
            start, end = parse_jp_dates(date_txt)
            out.append({"key": f"cl2027-{city}", "kind": "CL", "city": city, "venue": venue,
                        "start": start.isoformat() if start else None, "end": end.isoformat() if end else None,
                        "date_jp": date_txt, "url": urljoin(SITE, link["href"]) if link else None})
    print(f"CL schedule: {len(out)} events")
    return out


def news_items():
    soup = BeautifulSoup(get(NEWS), "html.parser")
    out = []
    for a in soup.select("a.List_item_inner[href]"):
        body = a.select_one(".List_body")
        if not body:
            continue
        date_el = body.select_one(".Date")
        date = date_el.get_text(strip=True) if date_el else ""
        title = body.get_text(" ", strip=True)
        for lab in body.select(".Calendar_Label"):
            title = title.replace(lab.get_text(strip=True), "", 1)
        title = title.replace(date, "").strip()
        out.append({"url": urljoin(SITE, a["href"]), "title": title, "date": date})
    return out


PJCS_RE = re.compile(r"ジャパンチャンピオンシップス\s*2027|PJCS\s*2027")


def pjcs_event(news):
    """PJCS 2027 entry: details come from the first news item that names it, if any."""
    ev = {"key": "pjcs2027", "kind": "PJCS", "city": "", "venue": "", "start": None, "end": None,
          "date_jp": "", "url": None}
    hits = [n for n in news if PJCS_RE.search(n["title"])
            and not re.search(r"優勝者|出場権|インタビュー|配信|結果", n["title"])
            and re.search(r"開催|エントリー|大会概要|日程", n["title"])]
    if hits:
        ev["url"] = hits[-1]["url"]  # oldest announcement in the list is usually the event page
        try:
            txt = zen2han(BeautifulSoup(get(ev["url"]), "html.parser").get_text("\n", strip=True))
            m = re.search(r"(?:日時|開催日)[:：]?\s*(\d{4}年[^\n]{3,40})", txt)
            if m:
                s, e = parse_jp_dates(m[1])
                ev["start"], ev["end"], ev["date_jp"] = (s.isoformat() if s else None,
                                                         e.isoformat() if e else None, m[1])
            m = re.search(r"(?:場所|開催場所|会場)[:：]?\s*([^\n]{2,40})", txt)
            if m:
                ev["venue"] = m[1].strip()
        except RuntimeError:
            pass
    return ev


# ---------- event details ----------

def jp_datetime(s, year_hint):
    """'10月9日(金)14:00' -> aware JST datetime, year inferred from the event year."""
    s = zen2han(s or "")
    m = re.search(r"(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日[^\d]*(?:(\d{1,2}):(\d{2}))?", s)
    if not m:
        return None
    y = int(m[1]) if m[1] else year_hint
    try:
        return dt.datetime(y, int(m[2]), int(m[3]), int(m[4] or 0), int(m[5] or 0), tzinfo=JST)
    except ValueError:
        return None


def details(ev):
    """Fetch the event page and its outline/entry pages; pull entry window, lottery, capacity, fee."""
    d = {"entry_from": "", "entry_to": "", "lottery": "", "capacity": "", "fee": ""}
    if not ev.get("url"):
        return d
    pages = [ev["url"]]
    soup = BeautifulSoup(get(ev["url"]), "html.parser")
    for a in soup.select("a[href]"):
        t = a.get_text(" ", strip=True)
        href = urljoin(ev["url"], a["href"])
        if re.search(r"大会概要|エントリー|応募|参加方法|募集", t) and "/info/" in href and href not in pages:
            pages.append(href)
    texts = [zen2han(soup.get_text("\n", strip=True))]
    for p in pages[1:4]:
        try:
            texts.append(zen2han(BeautifulSoup(get(p), "html.parser").get_text("\n", strip=True)))
        except RuntimeError:
            pass
    text = "\n".join(texts)
    m = re.search(r"【(?:受付期間|エントリー期間|応募期間)】\s*\n?\s*([^\n~]+?)\s*~\s*([^\n]+)", text)
    if m:
        d["entry_from"], d["entry_to"] = m[1].strip(), m[2].strip()
    m = re.search(r"【抽選結果(?:発表|のお知らせ)?】\s*\n?\s*([^\n]+)", text)
    if m:
        d["lottery"] = m[1].strip()
    m = re.search(r"【定員(?:数)?】\s*\n((?:[^\n【]*\n){1,12})", text)
    if m:
        lines = [l.strip("●・ ") for l in m[1].split("\n") if l.strip()]
        d["capacity"] = " · ".join(lines)[:300]
    m = re.search(r"参加費(?:用)?\s*\n?\s*([^\n]+)", text)
    if m:
        d["fee"] = m[1].strip()[:60]
    d["pages"] = pages[1:]
    return d


def status(ev, d, now=None):
    now = now or dt.datetime.now(JST)
    if not ev.get("url"):
        return "Details not announced yet"
    year = int((ev.get("start") or "2027")[:4])
    f = jp_datetime(d.get("entry_from"), year)
    t = jp_datetime(d.get("entry_to"), year)
    # entry windows open months before the event, so the year may be the year before
    if f and ev.get("start") and f.date() > dt.date.fromisoformat(ev["start"]):
        f = f.replace(year=f.year - 1)
    if t and ev.get("start") and t.date() > dt.date.fromisoformat(ev["start"]):
        t = t.replace(year=t.year - 1)
    lot = jp_datetime(d.get("lottery"), t.year if t else year)
    if lot and t and lot < t:
        lot = lot.replace(year=lot.year + 1)
    if not f or not t:
        return "Details out, entry dates TBA"
    if now < f:
        return "Not open yet"
    if now <= t:
        return "Open"
    if lot and now >= lot:
        return "Lottery results out"
    return "Closed"


# ---------- formatting ----------

JP_EN = [("マスターリーグ", "Masters"), ("シニアリーグ", "Seniors"), ("ジュニアリーグ", "Juniors"),
         ("オープンリーグ", "Open"), ("1日目大会", "Day 1"), ("2日目大会", "Day 2"), ("3日目大会", "Day 3"),
         ("1日目", "Day 1"), ("2日目", "Day 2"), ("3日目", "Day 3"), ("席", " seats"), ("名", " players"),
         ("無料", "Free"), ("各日", "each day"), (":", ": ")]


def to_en(s):
    for a, b in JP_EN:
        s = s.replace(a, b)
    s = re.sub(r":\s+", ": ", s)
    s = re.sub(r"(Masters|Seniors|Juniors|Open) · ", r"\1: ", s)
    return s


def when(s, ev):
    """Japanese date/time string -> 'Fri 9 Oct 2026, 2:00pm JST' (falls back to the raw text)."""
    year = int((ev.get("start") or "2027")[:4])
    x = jp_datetime(s, year)
    if not x:
        return s
    if ev.get("start") and x.date() > dt.date.fromisoformat(ev["start"]):
        x = x.replace(year=x.year - 1)
    out = x.strftime("%a %-d %b %Y")
    if re.search(r"\d{1,2}:\d{2}", zen2han(s)):
        out += ", " + x.strftime("%-I:%M%p").lower()
    return out + " JST"


def name_of(ev):
    if ev["kind"] == "PJCS":
        return "Pokémon Japan Championships 2027", "ポケモンジャパンチャンピオンシップス2027"
    en = PLACES.get(ev["city"], (ev["city"],))[0]
    return f"Champions League 2027 {en}", f"チャンピオンズリーグ2027 {ev['city']}"


def date_range(ev):
    if not ev.get("start"):
        return "Date TBA (PJCS is usually held around June)" if ev["kind"] == "PJCS" else "Date TBA"
    s, e = dt.date.fromisoformat(ev["start"]), dt.date.fromisoformat(ev["end"])
    if s == e:
        return s.strftime("%a %-d %b %Y")
    if s.month == e.month:
        return f"{s.strftime('%a %-d')} – {e.strftime('%a %-d %b %Y')}"
    return f"{s.strftime('%a %-d %b')} – {e.strftime('%a %-d %b %Y')}"


def place_info(ev):
    for k, v in PLACES.items():
        if k in ev.get("city", "") or k in ev.get("venue", ""):
            return v
    if "Aichi Sky Expo" in ev.get("venue", ""):
        return PLACES["愛知"]
    return None


def travel_block(ev):
    info = place_info(ev)
    if not info or not ev.get("start"):
        return ("✈️ Getting there: flights from SIN to Tokyo ~SGD 450–800 return, "
                "Osaka ~SGD 400–750 (venue TBA)")
    en, hub, ground = info
    lo, hi = FLIGHTS[hub]
    s, e = dt.date.fromisoformat(ev["start"]), dt.date.fromisoformat(ev["end"])
    out1, out2 = s - dt.timedelta(days=2), s - dt.timedelta(days=1)
    b1, b2 = e + dt.timedelta(days=1), e + dt.timedelta(days=2)

    def span(a, b):
        return f"{a.day}–{b.strftime('%-d %b')}" if a.month == b.month else f"{a.strftime('%-d %b')}–{b.strftime('%-d %b')}"

    lines = ["✈️ <b>Getting there from Singapore</b>",
             f"• Fly SIN ⇄ {hub}: ~SGD {lo:,}–{hi:,} return (economy)"]
    if ground:
        label, yen, dur = ground
        lines.append(f"• {label}: ~¥{yen:,} return (~SGD {round(yen / YEN_PER_SGD, -1):,.0f}), {dur}")
    if "Aichi Sky Expo" in ev.get("venue", ""):
        lines.append("• Aichi Sky Expo is next to Chubu Centrair Airport (NGO); "
                     "alt: fly to Tokyo + Shinkansen Tokyo ⇄ Nagoya ~¥23,000 return")
    if hub == "Osaka":
        lines.append("• Alt: fly to Tokyo + Shinkansen Tokyo ⇄ Shin-Osaka ~¥29,000 return")
    lines.append(f"• Fly out {span(out1, out2)} · Return {span(b1, b2)}")
    lines.append("<i>Assumes arriving 1–2 days before player check-in and flying home 1–2 days after "
                 "the event. Rough typical fares, not live prices.</i>")
    return "\n".join(lines)


def card(ev, d, st, prefix="🇯🇵"):
    en, jp = name_of(ev)
    venue_en = VENUES.get(ev.get("venue"), "")
    if venue_en == ev.get("venue"):
        venue_en = ""
    lines = [f"{prefix} <b>{esc(en)}</b>", f"<i>{esc(jp)}</i>", "",
             f"📅 {date_range(ev)}"]
    if ev.get("venue"):
        lines.append(f"📍 {esc(venue_en or ev['venue'])}" + (f" ({esc(ev['venue'])})" if venue_en else ""))
    lines.append("")
    lines.append(f"📝 Registration: <b>{esc(st)}</b>")
    if d.get("entry_from"):
        lines.append(f"🗓 Entry opens: {esc(when(d['entry_from'], ev))}")
        lines.append(f"⏰ Entry closes: {esc(when(d['entry_to'], ev))}")
    lines.append(f"🎲 Lottery results: {esc(when(d['lottery'], ev)) if d.get('lottery') else 'TBA'}")
    lines.append(f"👥 Capacity: {esc(to_en(d['capacity'])) if d.get('capacity') else 'TBA'}")
    if d.get("fee"):
        lines.append(f"💵 Entry fee: {esc(to_en(d['fee']))}")
    lines.append("")
    lines.append(travel_block(ev))
    if ev.get("url"):
        lines.append("")
        lines.append(f'🔗 <a href="{ev["url"]}">Official event page</a>'
                     + "".join(f' · <a href="{p}">Entry details</a>' for p in (d.get("pages") or [])[:1]))
    return "\n".join(lines)


ALERTS = {"Open": ("✅", "REGISTRATION NOW OPEN"), "Closed": ("🔒", "REGISTRATION CLOSED"),
          "Lottery results out": ("🎲", "LOTTERY RESULTS OUT"),
          "Details out, entry dates TBA": ("🆕", "EVENT DETAILS ANNOUNCED"),
          "Not open yet": ("🗓", "REGISTRATION DATES ANNOUNCED")}


def main():
    state = json.loads(STATE.read_text()) if STATE.exists() else {"events": {}, "news": []}
    print(f"mode={MODE} dry={DRY}")
    news = news_items()
    evs = [e for e in cl_schedule() if e.get("start") and dt.date.fromisoformat(e["start"]) >= FROM_DATE]
    evs.append(pjcs_event(news))
    cards = []
    for ev in evs:
        d = details(ev)
        st = status(ev, d)
        snap = {"status": st, "url": ev.get("url"), "entry_from": d["entry_from"], "entry_to": d["entry_to"],
                "lottery": d["lottery"], "capacity": d["capacity"], "fee": d["fee"], "start": ev.get("start"),
                "venue": ev.get("venue")}
        print(f"  {ev['key']}: {snap}")
        old = state["events"].get(ev["key"])
        if MODE == "digest":
            cards.append(card(ev, d, st))
        elif MODE == "check" and old is not None:
            if old.get("status") != st and st in ALERTS:
                icon, word = ALERTS[st]
                if st == "Lottery results out":
                    msg = (f"{icon} <b><u>{word}</u></b>: {esc(name_of(ev)[0])}\n"
                           f"Check your result on the Trainers Website (My Page).")
                    if ev.get("url"):
                        msg += f'\n🔗 <a href="{ev["url"]}">Official event page</a>'
                else:
                    msg = f"{icon} <b><u>{word}</u></b>\n\n" + card(ev, d, st)
                send(msg)
            else:
                changed = [k for k in ("entry_from", "entry_to", "lottery", "capacity", "fee", "start", "venue")
                           if (old.get(k) or "") != (snap.get(k) or "")]
                if changed:
                    send("🔔 <b>Update</b>\n\n" + card(ev, d, st))
        elif MODE == "check" and old is None:
            send("🆕 <b><u>NEW EVENT ANNOUNCED</u></b>\n\n" + card(ev, d, st))
        state["events"][ev["key"]] = snap
    # news alerts for CL / PJCS announcements
    seen = set(state.get("news", []))
    for n in news:
        if n["url"] in seen:
            continue
        if MODE == "check" and re.search(r"チャンピオンズリーグ\s*2027|ジャパンチャンピオンシップス\s*2027|PJCS\s*2027",
                                         n["title"]) and "優勝者" not in n["title"]:
            send(f"📢 <b>Official news</b>\n{esc(n['title'])}\n🔗 <a href=\"{n['url']}\">Read on pokemon-card.com</a>")
        seen.add(n["url"])
    state["news"] = sorted(seen)
    if MODE == "digest" and cards:
        header = ("🇯🇵 <b>Japan big events forecast 2027</b>\nChampions League &amp; Japan Championships "
                  "(after 26 Dec)")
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
