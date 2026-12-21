"""Singapore card-show tracker (GitHub version of the Zapier "Singapore Card Tradeshow Notifier").

Reads the Singapore card-show listing pages, has a free GitHub Models AI pull out each show
(name, dates, hours, venue, admission), keeps the list in state/cardshow.json and posts:
  * Mondays: a roundup of this week's shows, grouped by region
  * other days: only newly announced shows (starting within 2 weeks) and date/time/venue changes

MODE: auto (default: roundup on Mondays, updates otherwise; seed on the very first run)
      | roundup | updates | seed (save the list, post nothing)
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
    "https://thesmartlocal.com/read/card-shows-singapore/",
    "https://sgcardshow.com/",
    "https://tcgtalk.com/guides/singapore-pokemon-tradeshows-2026",
]
AI_URLS = [("https://models.github.ai/inference/chat/completions", True),
           ("https://models.inference.ai.azure.com/chat/completions", False)]
AI_MODEL = os.environ.get("CARDSHOW_MODEL", "openai/gpt-4.1-mini")
GH_TOKEN = os.environ.get("GITHUB_TOKEN", "")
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
PAGE_MAX = 14000          # characters of page text per AI call (free tier allows ~8k tokens in)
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

EXTRACT_PROMPT = """You read one Singapore card-show listing page and list the trading card shows on it.
Today is {today}. Return JSON only: {{"shows": [ ... ]}}. Each show:
{{"name": "...", "start_date": "YYYY-MM-DD", "end_date": "YYYY-MM-DD", "hours": "11am–9pm or empty",
 "venue": "venue and hall/unit or empty", "admission": "Free entry / Tickets from $25 / empty",
 "region": "Central|North|North-East|East|West|South or empty"}}
Rules:
- Only card shows, card conventions, TCG tradeshows and trade fairs held in Singapore (any card game).
- Leave out tournaments and competitive events (championships, regionals, leagues, cups, pre-releases).
- Leave out events whose last day is before today, and events starting after {until}.
- Only include an event when the page states its dates. Never guess dates, hours or venues.
- A series with several separate weekends: one item per weekend.
- Hours as "11am–9pm"; if days differ, "Sat 11am–9pm, Sun 11am–8pm".
If the page lists none, return {{"shows": []}}."""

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


RAW = []


def fetch(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=30)
        r.raise_for_status()
        RAW.append(f"===== {url} =====\n" + "\n".join(re.findall(r"<script[^>]*application/ld\+json[^>]*>([\s\S]*?)</script>", r.text, re.I)) + "\n----- text -----\n" + page_text(r.text.replace("application/ld+json", "x"))[:9000])
        return page_text(r.text)
    except Exception as e:  # noqa: BLE001
        print(f"  ! could not read {url}: {e}"); LOG.append(f"could not read {url}: {e}")
        return ""


def extract(url, text, today, until):
    prompt = EXTRACT_PROMPT.format(today=today, until=until)
    for attempt in range(4):
        ai_url, prefixed = AI_URLS[attempt % 2]
        model = AI_MODEL if prefixed else AI_MODEL.split("/")[-1]
        try:
            r = requests.post(ai_url, timeout=90, allow_redirects=False, headers={
                "Authorization": f"Bearer {GH_TOKEN}", "Content-Type": "application/json",
                "Accept": "application/json", "X-GitHub-Api-Version": "2022-11-28"}, json={
                "model": model, "temperature": 0, "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": prompt},
                             {"role": "user", "content": f"Page: {url}\n\n{text}"}]})
            if r.status_code == 429:
                time.sleep(20 * (attempt + 1))
                continue
            if r.status_code >= 400:
                LOG.append(f"AI {r.status_code} for {url}: {r.text[:300]}")
            r.raise_for_status()
            try:
                content = r.json()["choices"][0]["message"]["content"] or ""
            except Exception:  # noqa: BLE001
                LOG.append(f"AI reply not JSON from {ai_url} ({r.status_code}, {r.headers.get('content-type')}): {r.text[:300]!r}")
                raise
            m = re.search(r"\{[\s\S]*\}", content)
            if not m:
                LOG.append(f"AI content had no JSON: {content[:300]!r}")
            shows = json.loads(m.group(0) if m else content).get("shows", [])
            for s in shows:
                s["url"] = url
            return shows
        except Exception as e:  # noqa: BLE001
            print(f"  ! AI read failed for {url} (try {attempt + 1}): {e}"); LOG.append(f"AI read failed for {url}: {e}")
            time.sleep(5)
    return []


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


def new_show_message(s):
    lines = ["🆕 New card show announced", "", show_block(s, "")]
    if s.get("url"):
        lines.append(f"🔗 {s['url']}")
    return "\n".join(lines)


def changed_show_message(s, changes):
    lines = [f"⏰ Card show update: {s['name']}", ""]
    lines += [f"{f}: {b or 'not given'} → {a}" for f, b, a in changes]
    lines += ["", "Latest details:", show_block(s, "")]
    if s.get("url"):
        lines.append(f"🔗 {s['url']}")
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
        raise SystemExit("No bot token/thread or poster hook set; nothing sent.")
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
    print(f"today {today} · mode {mode} · model {AI_MODEL}")

    found, pages_read = [], 0
    for url in SOURCES:
        text = fetch(url)
        if not text:
            continue
        pages_read += 1
        got = extract(url, text, today, track_until)
        print(f"  {url}: {len(text)} chars, {len(got)} shows")
        LOG.append(f"{url}: {len(text)} chars read, {len(got)} shows; starts: {text[:160]!r}")
        found += got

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
        Path("previews/cardshow_raw.txt").write_text("\n\n".join(RAW))
        print("\n(dry run: nothing posted, list not saved)")
        return
    STATE.write_text(json.dumps(next_state, ensure_ascii=False, indent=1) + "\n")  # save first: never post twice
    for m in messages:
        send(m)


if __name__ == "__main__":
    main()
