"""Singapore card-show tracker (GitHub version of the Zapier "Singapore Card Tradeshow Notifier").

Reads the Singapore card-show listing pages directly, with no AI: the schema.org event data on
sgcardshow.com and tcgtalk.com, and the ZaynTCG trade-show list (name, dates, hours, venue), keeps the list in state/cardshow.json and posts:
  * Mondays: a roundup of this week's shows, grouped by region
  * other days: only newly announced shows (starting within 2 weeks) and date/time/venue changes

MODE: auto (default: roundup on Mondays, updates otherwise; seed on the very first run)
      | roundup | updates | seed (save the list, post nothing)
      | tomorrow (evening reminder of shows running tomorrow; only records that the reminder went out)
DRY_RUN=1 prints and writes previews/cardshow_preview.txt instead of posting or saving.

Posting: either straight to Telegram with CARDSHOW_BOT_TOKEN + CARDSHOW_THREAD_ID, or, if no
token is set, through the existing "MP Tradeshow Poster" Zap hook (CARDSHOW_HOOK_URL).
"""
import datetime as dt
import html
import json
import os
import re
import time
from pathlib import Path

import requests

SOURCES = [
    "https://www.zayntcg.com/trade-shows",
    "https://sgcardshow.com/",
    "https://tcgtalk.com/guides/singapore-pokemon-tradeshows-2026",
]
TOKEN = os.environ.get("CARDSHOW_BOT_TOKEN", "")
CHAT_ID = os.environ.get("CARDSHOW_CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("CARDSHOW_THREAD_ID", "")
HOOK_URL = os.environ.get("CARDSHOW_HOOK_URL", "")
DRY = os.environ.get("DRY_RUN", "1") != "0"
MODE = os.environ.get("MODE", "auto")
STATE = Path("state/cardshow.json")
PREVIEW = Path("previews/cardshow_preview.txt")
LOG = []
SGT = dt.timezone(dt.timedelta(hours=8))
PAGE_MAX = 400000
ANNOUNCE_WITHIN_DAYS = 13
TRACK_WITHIN_DAYS = 70
TEXT_MAX = 4000
HEADERS = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                         "(KHTML, like Gecko) Chrome/124 Safari/537.36", "Accept-Language": "en-SG,en;q=0.9"}
NOT_A_SHOW = re.compile(r"championship|tournament|\bleague\b|regional|\bcup\b|pre-?release", re.I)

REGIONS = ["Central", "North", "North-East", "East", "West", "South"]
REGION_ORDER = REGIONS + ["Other", "Venue TBC"]
KEYWORDS = [
    ("South", ["sentosa", "harbourfront", "harbour front", "vivocity", "keppel", "telok blangah", "labrador", "resorts world"]),
    ("North-East", ["serangoon", "nex mall", "nex ", "hougang", "sengkang", "punggol", "compass one", "waterway point", "ang mo kio", "seletar", "buangkok"]),
    ("North", ["woodlands", "yishun", "sembawang", "causeway point", "northpoint", "admiralty", "kranji", "mandai"]),
    ("West", ["jurong", "venture ave", "perennial business city", "bukit panjang", "boon lay", "clementi", "west coast", "choa chu kang", "bukit batok", " imm ", " jem ", "westgate", "pioneer", "lot one", "tengah"]),
    ("East", ["singapore expo", "expo hall", "changi", "tampines", "bedok", "pasir ris", "east coast", "simei", "eastpoint", "jewel", "katong", "parkway parade", "marine parade", "kembangan", "eunos"]),
    ("Central", ["orchard", "scape", "suntec", "raffles", "marina", "outram", "tan boon liat", "kallang", "pico", "aperia", "centrepoint", "far east plaza", "scotts", "city square", "kitchener", "bugis", "beach road", "concourse", "junction 8", "bishan", "macpherson", "grantral", "paya lebar", "novena", "toa payoh", "chinatown", "dhoby", "plaza singapura", "funan", "peninsula", "sim lim", "tanjong pagar", "queenstown", "bukit timah", "geylang", "balestier", "little india", "clarke quay", "somerset", "tiong bahru", "redhill", "farrer"]),
]

DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def d(iso):
    return dt.date.fromisoformat(iso)


def day_label(iso):
    x = d(iso)
    return f"{DAYS[x.weekday()]} {x.day} {MONTHS[x.month - 1]} {x.year}"


def date_range(start, end):
    a, b = d(start), d(end or start)
    if a == b:
        return day_label(start)
    if (a.year, a.month) == (b.year, b.month):
        return f"{DAYS[a.weekday()]} {a.day} – {DAYS[b.weekday()]} {b.day} {MONTHS[b.month - 1]} {b.year}"
    if a.year == b.year:
        return f"{DAYS[a.weekday()]} {a.day} {MONTHS[a.month - 1]} – {DAYS[b.weekday()]} {b.day} {MONTHS[b.month - 1]} {b.year}"
    return f"{day_label(start)} – {day_label(end)}"


def norm(s):
    return re.sub(r"[\s–—\-.,·]|to", "", (s or "").lower())


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40]


def region_of(s):
    v = f" {(s.get('venue') or '').lower()} "
    if v.strip():
        for region, words in KEYWORDS:
            if any(w in v for w in words):
                return region
    f = (s.get("region") or "").strip().lower()
    for r in REGIONS:
        if r.lower() == f:
            return r
    return "Other" if v.strip() else "Venue TBC"


def page_text(raw):
    structured = "\n".join(m.strip() for m in re.findall(
        r"<script[^>]*application/ld\+json[^>]*>([\s\S]*?)</script>", raw, re.I) if "Event" in m)[:4000]
    body = re.sub(r"<(script|style|noscript|svg)[\s\S]*?</\1>", " ", raw, flags=re.I)
    body = re.sub(r"<(br|/p|/div|/li|/h\d|/tr|/section|/article)[^>]*>", "\n", body, flags=re.I)
    body = html.unescape(re.sub(r"<[^>]+>", " ", body))
    body = re.sub(r"[ \t\f\v\r]+", " ", body)
    body = re.sub(r"\n[ ]+", "\n", body)
    body = re.sub(r"\n{2,}", "\n", body).strip()
    text = (f"Structured event data:\n{structured}\n\nPage text:\n" if structured else "") + body
    return text[:PAGE_MAX]


MON = {m: i + 1 for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])}


def fetch_raw(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()
        if r.encoding in (None, "ISO-8859-1"):
            r.encoding = "utf-8"
        return r.text
    except Exception as e:  # noqa: BLE001
        LOG.append(f"could not read {url}: {e}")
        return ""


def guess_year(month, day, today):
    t = d(today)
    for y in (t.year - 1, t.year, t.year + 1):
        try:
            x = dt.date(y, month, day)
        except ValueError:
            continue
        if -60 <= (x - t).days < 300:
            return y
    return t.year


def fmt_time(t):
    ap = "am" if t.hour < 12 else "pm"
    h12 = t.hour % 12 or 12
    return f"{h12}{':%02d' % t.minute if t.minute else ''}{ap}"


def fmt_hours(raw):
    return re.sub(r"\s+", "", raw).replace("nn", "pm").replace("-", "–")


def from_ld(url, raw):
    """schema.org Event entries (sgcardshow.com, tcgtalk.com)."""
    out = []

    def walk(o):
        if isinstance(o, dict):
            t = o.get("@type")
            t = t if isinstance(t, list) else [t]
            if any(isinstance(x, str) and x.endswith("Event") for x in t) and o.get("startDate"):
                out.append(o)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    for blob in re.findall(r"<script[^>]*application/ld\+json[^>]*>([\s\S]*?)</script>", raw, re.I):
        try:
            walk(json.loads(blob))
        except Exception:  # noqa: BLE001
            continue
    shows = []
    for e in out:
        try:
            a = dt.datetime.fromisoformat(e["startDate"].replace("Z", "+00:00"))
            b = dt.datetime.fromisoformat((e.get("endDate") or e["startDate"]).replace("Z", "+00:00"))
        except ValueError:
            continue
        loc = e.get("location") or {}
        loc = loc[0] if isinstance(loc, list) and loc else loc
        venue = loc.get("name", "") if isinstance(loc, dict) else str(loc)
        addr = loc.get("address", "") if isinstance(loc, dict) else ""
        if isinstance(addr, dict):
            addr = addr.get("streetAddress", "")
        hours = f"{fmt_time(a)}–{fmt_time(b)}" if "T" in e["startDate"] and (a.hour or a.minute) else ""
        offers = e.get("offers") or []
        offers = offers if isinstance(offers, list) else [offers]
        prices = []
        for o in offers:
            try:
                prices.append(float(o.get("price")))
            except (TypeError, ValueError, AttributeError):
                pass
        admission = "Free entry" if prices and min(prices) == 0 else (f"Tickets from ${min(prices):g}" if prices else "")
        shows.append({"name": html.unescape(e.get("name", "")).strip(), "start_date": a.date().isoformat(),
                      "end_date": b.date().isoformat(), "hours": hours, "venue": html.unescape(venue).strip(),
                      "admission": admission, "region": region_of({"venue": f"{venue} {addr}"}), "url": url})
    return shows


ZDATE = re.compile(r"^[A-Z][a-z]{2}(?:–[A-Z][a-z]{2})?, (\d{1,2})(?: ([A-Z][a-z]{2}))?(?: ?– ?(\d{1,2}))? ([A-Z][a-z]{2})\b")
ZHOURS = re.compile(r"(\d{1,2}(?::\d{2})?\s*(?:am|pm|nn)\s*-\s*\d{1,2}(?::\d{2})?\s*(?:am|pm|nn))\s*$", re.I)


def from_zayn(url, raw, today):
    """ZaynTCG list: name / days, dates / venue / address + hours."""
    lines = [x.strip() for x in page_text(raw.replace("application/ld+json", "x")).split("\n")]
    shows = []
    for i, line in enumerate(lines):
        m = ZDATE.match(line)
        if not m or i == 0 or i + 2 >= len(lines):
            continue
        d1, mon1, d2, mon2 = m.groups()
        sm, em = MON.get(mon1 or mon2), MON.get(mon2)
        if not sm or not em:
            continue
        sd, ed = int(d1), int(d2 or d1)
        sy = guess_year(sm, sd, today)
        ey = sy + 1 if em < sm else sy
        name, venue, addr = lines[i - 1], lines[i + 1], lines[i + 2]
        h = ZHOURS.search(addr)
        shows.append({"name": name, "start_date": dt.date(sy, sm, sd).isoformat(), "end_date": dt.date(ey, em, ed).isoformat(),
                      "hours": fmt_hours(h.group(1)) if h else "", "venue": venue, "admission": "",
                      "region": region_of({"venue": f"{venue} {addr}"}), "url": url})
    return shows


def key_name(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower().replace("!", "i"))


# Organisers' own pages, used instead of the listing sites the shows are read from.
# Only links checked against the organiser are listed here; add more as they're confirmed.
OFFICIAL_LINKS = [
    (re.compile(r"singapore card show", re.I), "https://www.sgcardshow.com"),
    (re.compile(r"\bnexus\b", re.I), "https://www.instagram.com/thenexustradeshow/"),
]
AGGREGATORS = re.compile(r"zayntcg|tcgtalk|thesmartlocal", re.I)


def official_link(s):
    for pat, url in OFFICIAL_LINKS:
        if pat.search(s.get("name", "")):
            return url
    url = s.get("url") or ""
    return "" if not url or AGGREGATORS.search(url) else url


def show_block(s, marker, with_region=True):
    lines = [f"{marker}{s['name']}", f"📅 {date_range(s['start'], s['end'])}"]
    if s.get("hours"):
        lines.append(f"🕐 {s['hours']}")
    region = region_of(s)
    if s.get("venue"):
        lines.append(f"📍 {s['venue']}" + (f" ({region})" if with_region and region != "Other" else ""))
    if s.get("admission"):
        lines.append(f"🎟 {s['admission']}")
    return "\n".join(lines)


def pack(header, blocks, footer):
    out, cur = [], header
    for b in blocks:
        add = f"\n\n{b}"
        if len(cur) + len(add) + len(footer) + 2 > TEXT_MAX and cur != header:
            out.append(cur)
            cur = f"{header} (cont.){add}"
        else:
            cur += add
    out.append(f"{cur}\n\n{footer}")
    return out


def roundup_messages(shows, today, last_roundup):
    week_end = (d(today) + dt.timedelta(days=6)).isoformat()
    this_week = sorted([s for s in shows if s["start"] <= week_end], key=lambda s: (s["start"], s["name"]))

    def mark(s):
        if s.get("firstSeen", "") > last_roundup:
            return "🆕 "
        if s.get("changedAt") and s["changedAt"] > last_roundup:
            return "⏰ Updated · "
        return "• "
    header = f"🃏 Singapore Card Shows · week of {day_label(today)}"
    footer = ("🆕 = newly announced · ⏰ = dates, times or venue changed\n"
              "Details come from organiser pages and event listings, so check with the organiser before you go.")
    if not this_week:
        return [f"{header}\n\nNo card shows this week.\n\n{footer}"]
    blocks = []
    groups = [(r, [s for s in this_week if region_of(s) == r]) for r in REGION_ORDER]
    groups = [g for g in groups if g[1]]
    for i, (r, items) in enumerate(groups):
        head = ("THIS WEEK\n\n" if i == 0 else "") + f"▸ {r.upper()}"
        for j, s in enumerate(items):
            blocks.append((f"{head}\n" if j == 0 else "") + show_block(s, mark(s), False))
    blocks.append(f"Next week's shows will be posted on {day_label((d(today) + dt.timedelta(days=7)).isoformat())}.")
    return pack(header, blocks, footer)


def tomorrow_messages(shows, tomorrow):
    items = sorted([s for s in shows if s["start"] <= tomorrow <= s["end"]], key=lambda s: (region_of(s), s["start"], s["name"]))
    if not items:
        return []
    header = f"⏰ REMINDER · Card shows TOMORROW ({day_label(tomorrow)})"
    blocks = []
    for s in items:
        b = show_block(s, "• ")
        if s["start"] < tomorrow:
            n = (d(tomorrow) - d(s["start"])).days + 1
            total = (d(s["end"]) - d(s["start"])).days + 1
            b += f"\n🔁 Day {n} of {total}"
        elif s["end"] > s["start"]:
            b += f"\n🔁 Day 1 of {(d(s['end']) - d(s['start'])).days + 1}"
        if official_link(s):
            b += f"\n🔗 {official_link(s)}"
        blocks.append(b)
    footer = "Details come from organiser pages and event listings, so check with the organiser before you go."
    return pack(header, blocks, footer)


def new_show_message(s):
    lines = ["🆕 New card show announced", "", show_block(s, "")]
    if official_link(s):
        lines.append(f"🔗 {official_link(s)}")
    return "\n".join(lines)


def changed_show_message(s, changes):
    lines = [f"⏰ Card show update: {s['name']}", ""]
    lines += [f"{f}: {b or 'not given'} → {a}" for f, b, a in changes]
    lines += ["", "Latest details:", show_block(s, "")]
    if official_link(s):
        lines.append(f"🔗 {official_link(s)}")
    return "\n".join(lines)


def send(text):
    if TOKEN and THREAD_ID:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data={
            "chat_id": CHAT_ID, "message_thread_id": THREAD_ID, "text": text,
            "disable_web_page_preview": "true"}, timeout=30)
    elif HOOK_URL:
        r = requests.post(HOOK_URL, json={"method": "sendMessage", "photo": "", "caption": "", "media": "",
                                          "text": text, "reply_parameters": "", "ref": "note"}, timeout=30)
    else:
        print("No CARDSHOW_HOOK_URL secret or bot token set yet; nothing sent.")
        return
    r.raise_for_status()
    time.sleep(5)


def main():
    now = dt.datetime.now(SGT)
    today = now.date().isoformat()
    announce_until = (now.date() + dt.timedelta(days=ANNOUNCE_WITHIN_DAYS)).isoformat()
    track_until = (now.date() + dt.timedelta(days=TRACK_WITHIN_DAYS)).isoformat()
    state = json.loads(STATE.read_text()) if STATE.exists() else {"shows": {}, "lastRoundup": ""}
    first_run = not state["shows"] and not state["lastRoundup"]
    mode = MODE if MODE != "auto" else ("seed" if first_run else "roundup" if now.weekday() == 0 else "updates")
    print(f"today {today} · mode {mode}")
    if TOKEN:
        try:
            me = requests.get(f"https://api.telegram.org/bot{TOKEN}/getMe", timeout=30).json()
            print("posting as @" + str(me.get("result", {}).get("username")) if me.get("ok") else f"bot token check failed: {me.get('description')}")
        except Exception as e:  # noqa: BLE001
            print("bot token check error:", type(e).__name__)

    found, pages_read = [], 0
    for url in SOURCES:
        raw = fetch_raw(url)
        if not raw:
            continue
        pages_read += 1
        got = from_zayn(url, raw, today) if "zayntcg" in url else from_ld(url, raw)
        LOG.append(f"{url}: {len(got)} listings")
        for g in got:  # skip a show an earlier source already listed
            if any(key_name(g["name"])[:6] == key_name(f["name"])[:6] and g["start_date"] <= f["end_date"]
                   and f["start_date"] <= g["end_date"] for f in found):
                continue  # same show with overlapping dates on two sites: keep the first site's version
            if any(g["start_date"] == f["start_date"] and (key_name(g["name"]) == key_name(f["name"])
                   or key_name(g["name"])[:6] == key_name(f["name"])[:6]
                   or (key_name(g["venue"])[:10] and key_name(g["venue"])[:10] == key_name(f["venue"])[:10]))
                   for f in found):
                continue
            found.append(g)

    known = {k: v for k, v in state["shows"].items() if v["end"] >= today and not NOT_A_SHOW.search(v["name"])}
    shows = {k: dict(v) for k, v in known.items()}
    by_name = {}
    for v in known.values():
        by_name.setdefault(norm(v["name"]), []).append(v["id"])
    added, changed, seen = [], [], set()
    iso = re.compile(r"^\d{4}-\d{2}-\d{2}$")
    for f in found:
        name = (f.get("name") or "").strip()
        start = (f.get("start_date") or "").strip()
        end = (f.get("end_date") or "").strip() or start
        if not name or not iso.match(start) or not iso.match(end) or end < start or end < today:
            continue
        if NOT_A_SHOW.search(name) or start > track_until:
            continue
        key = f"{norm(name)}|{start}"
        if key in seen:
            continue
        seen.add(key)
        fresh = {"name": name, "start": start, "end": end, "hours": (f.get("hours") or "").strip(),
                 "venue": (f.get("venue") or "").strip(), "admission": (f.get("admission") or "").strip(),
                 "url": f.get("url", ""), "region": (f.get("region") or "").strip()}
        new_id = f"{slug(name)}-{start}"
        prev = shows.get(new_id)
        if not prev:
            # Same show under the same name, now on other dates, and not also listed on its old dates: a date change.
            for pid in by_name.get(norm(name), []):
                p = shows.get(pid)
                if p and f"{norm(name)}|{p['start']}" not in {f"{norm(x.get('name'))}|{x.get('start_date')}" for x in found}:
                    prev = p
                    break
        if not prev:
            s = {"id": new_id, **fresh, "firstSeen": today, "changedAt": ""}
            shows[new_id] = s
            if s["start"] <= announce_until:
                added.append(s)
            continue
        changes = []
        if (fresh["start"], fresh["end"]) != (prev["start"], prev["end"]):
            changes.append(("Dates", date_range(prev["start"], prev["end"]), date_range(fresh["start"], fresh["end"])))
        if fresh["hours"] and prev.get("hours") and norm(fresh["hours"]) != norm(prev["hours"]):
            changes.append(("Hours", prev["hours"], fresh["hours"]))
        if fresh["venue"] and prev.get("venue") and norm(fresh["venue"]) != norm(prev["venue"]):
            changes.append(("Venue", prev["venue"], fresh["venue"]))
        merged = {**prev, "start": fresh["start"], "end": fresh["end"],
                  "hours": fresh["hours"] or prev.get("hours", ""), "venue": fresh["venue"] or prev.get("venue", ""),
                  "admission": fresh["admission"] or prev.get("admission", ""), "url": fresh["url"] or prev.get("url", ""),
                  "region": fresh["region"] or prev.get("region", ""),
                  "changedAt": today if changes else prev.get("changedAt", "")}
        shows[prev["id"]] = merged
        if changes and (merged["start"] <= announce_until or prev["start"] <= announce_until):
            changed.append((merged, changes))

    upcoming = [s for s in shows.values() if s["end"] >= today and s["start"] <= track_until]
    messages = []
    if mode == "roundup":
        messages = roundup_messages(upcoming, today, state["lastRoundup"] or "0000-00-00")
    elif mode == "tomorrow":
        tomorrow = (now.date() + dt.timedelta(days=1)).isoformat()
        if state.get("lastReminder") == tomorrow:
            print(f"Reminder for {tomorrow} already sent.")
        else:
            messages = tomorrow_messages(upcoming, tomorrow)
    elif mode == "updates":
        messages = [new_show_message(s) for s in sorted(added, key=lambda s: s["start"])]
        messages += [changed_show_message(s, c) for s, c in changed]
    next_state = {"shows": {s["id"]: s for s in sorted(upcoming, key=lambda s: s["start"])},
                  "lastRoundup": today if mode in ("roundup", "seed") else state["lastRoundup"]}

    summary = [f"Card-show tracker · {today} · mode {mode} · {pages_read}/{len(SOURCES)} pages read · "
               f"{len(found)} listings → {len(upcoming)} upcoming shows · {len(messages)} post(s)", ""]
    summary.append("Tracked list:")
    for s in sorted(upcoming, key=lambda s: s["start"]):
        summary.append(f"  - {s['name']} · {date_range(s['start'], s['end'])} · {s.get('venue') or 'venue TBC'} "
                       f"({region_of(s)}) · {s.get('hours') or 'hours TBC'} · {s.get('admission') or ''}")
    if added:
        summary.append("New: " + ", ".join(f"{s['name']} ({s['start']})" for s in added))
    for s, c in changed:
        summary.append(f"Changed: {s['name']}: " + "; ".join(f"{f} {b} → {a}" for f, b, a in c))
    summary += ["", "Log:"] + [f"  {x}" for x in LOG]
    report = "\n".join(summary) + "\n\n" + "\n\n----- post -----\n\n".join(messages)
    print(report)

    if DRY:
        PREVIEW.parent.mkdir(exist_ok=True)
        PREVIEW.write_text(report + "\n")
        print("\n(dry run: nothing posted, list not saved)")
        return
    if messages and not (HOOK_URL or (TOKEN and THREAD_ID)):
        print("Posting is not set up yet (add the CARDSHOW_HOOK_URL secret); list not saved so nothing is lost.")
        return
    if mode == "tomorrow":
        # Leave the tracked list untouched so the 6am run still announces any changes it finds;
        # only record that tomorrow's reminder has gone out.
        if messages:
            state["lastReminder"] = (now.date() + dt.timedelta(days=1)).isoformat()
            STATE.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n")
        for m in messages:
            send(m)
        return
    next_state["lastReminder"] = state.get("lastReminder", "")
    STATE.write_text(json.dumps(next_state, ensure_ascii=False, indent=1) + "\n")  # save first: never post twice
    for m in messages:
        send(m)


if __name__ == "__main__":
    main()
