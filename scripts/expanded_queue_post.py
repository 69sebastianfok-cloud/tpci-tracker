"""Expanded / GLC winning lists found by the 5am trawl (Pokecabook エクストラ, X), posted to topic 11374.

The trawl (a Claude scheduled task) writes state/expanded_queue.json: {id: entry}
  id    = "<event date YYYYMMDD>-<deck code>" or "<YYYYMMDD>-x<X post number>"
  entry = {"event": str, "format": "Expanded" | "GLC", "region": "Japan" | "...", "place": "1st",
           "pax": int | null, "player": str, "deck": "English deck name", "code": "JP deck code or empty",
           "img": "decklist image URL when there is no code", "matchups": "text or empty",
           "source": "page or X post with the result", "matchups_source": "X post the matchups came from, or empty"}
This script writes only state/expanded_queue_posted.json, saved before sending so nothing posts twice.
Env: BOT_TOKEN, THREAD_ID (11374), DRY_RUN=1 prints only.
"""
import datetime as dt
import json
import os
import re
import time
from pathlib import Path

import requests

TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID = os.environ.get("CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("THREAD_ID", "11374")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN
QUEUE = Path(os.environ.get("QUEUE_FILE", "state/expanded_queue.json"))
POSTED = Path(os.environ.get("POSTED_FILE", "state/expanded_queue_posted.json"))
FORMATS = set(os.environ.get("QUEUE_FORMATS", "Expanded,GLC").split(","))
PER_LIST = os.environ.get("PER_LIST") == "1"  # one post per list (League Cups: every list is its own event)
MAX_AGE_DAYS, KEEP_DAYS, MAX_PER_RUN = int(os.environ.get("MAX_AGE_DAYS") or 14), 90, 30
CODE_RE = re.compile(r"^[A-Za-z0-9]{6}-[A-Za-z0-9]{6}-[A-Za-z0-9]{6}$")
IMG_OK = ("https://pbs.twimg.com/media/", "https://pokecabook.com/", "https://www.pokemon-card.com/", "https://limitlesstcg")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
JST = dt.timezone(dt.timedelta(hours=9))


def load(p):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def day(back):
    return (dt.datetime.now(JST) - dt.timedelta(days=back)).strftime("%Y%m%d")


def s(v):
    return v.strip() if isinstance(v, str) else ""


def tg(method, data, files=None):
    for _ in range(4):
        j = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data, files=files, timeout=120).json()
        if j.get("ok"):
            return j["result"]
        if j.get("error_code") == 429:
            time.sleep(int(j.get("parameters", {}).get("retry_after", 10)) + 1)
            continue
        raise RuntimeError(f"{method}: {j.get('error_code')} {j.get('description')}")
    raise RuntimeError(f"{method}: rate limited")


def when(d):
    return d["date_note"] or f"{MONTHS[int(d['bucket'][4:6]) - 1]} {int(d['bucket'][6:8])}"


def block(n, d):
    pax = f" of {d['pax']} players" if d["pax"] else ""
    out = f"{n}. Deck: {d['deck']}\nResult: {d['place']}{pax}" + (f", player {d['player']}" if d["player"] else "")
    if d["matchups"]:
        out += "\nMatchups:\n" + d["matchups"]
        if d["matchups_source"] and d["matchups_source"] != d["source"]:
            out += f"\nMatchups from: {d['matchups_source']}"
    return out


def build(decks):
    """One album per archetype per event (up to 10 photos); single lists of an event share one album."""
    if PER_LIST:
        out = []
        for d in sorted(decks, key=lambda d: (d["archetype"], d["bucket"])):
            body = block(1, d)[3:]
            cap = (f"🏆 {d['event']} · {when(d)}" + (f" · {d['region']}" if d["region"] else "")
                   + f"\nFormat: {d['format']}\n{body}\n{d['source']}")
            fits = len(cap) <= 1024
            out.append({"photos": [(d["photo"], d["backup"])], "caption": cap if fits else cap.split("\nMatchups:")[0],
                        "text": "" if fits else cap[:4096]})
        return out
    events = {}
    for d in decks:
        events.setdefault((d["bucket"], d["event"].lower()), []).append(d)
    msgs = []
    for items in events.values():
        groups = {}
        for d in items:
            groups.setdefault(d["archetype"].lower(), []).append(d)
        multi = sorted([g for g in groups.values() if len(g) > 1], key=lambda g: (-len(g), g[0]["archetype"]))
        singles = sorted([g[0] for g in groups.values() if len(g) == 1], key=lambda d: d["archetype"])
        bundles = [(g[0]["archetype"], g[i:i + 10]) for g in multi for i in range(0, len(g), 10)]
        bundles += [("Other winning decks" if multi or len(singles) > 1 else singles[0]["archetype"], singles[i:i + 10])
                    for i in range(0, len(singles), 10)]
        for title, b in bundles:
            d0 = b[0]
            sources = sorted({d["source"] for d in b})
            head = (f"🏆 {d0['event']} · {when(d0)}" + (f" · {d0['region']}" if d0["region"] else "")
                    + f"\nFormat: {d0['format']} · {title} · {len(b)} winning list{'s' if len(b) > 1 else ''}")
            blocks = [block(i + 1, d) for i, d in enumerate(b)]
            if title == "Other winning decks":
                blocks = [x if d["deck"].lower().startswith(d["archetype"].lower()) else x.replace(f"{i + 1}. Deck:", f"{i + 1}. [{d['archetype']}] Deck:", 1) for i, (x, d) in enumerate(zip(blocks, b))]
            full = head + "\n\n" + "\n\n".join(blocks) + "\n\n" + "\n".join(sources)
            if len(full) <= 1024:
                msgs.append({"photos": [(d["photo"], d["backup"]) for d in b], "caption": full, "text": ""})
            else:
                msgs.append({"photos": [(d["photo"], d["backup"]) for d in b], "caption": head + "\nDetails below, in album order.",
                             "text": full[:4096]})
    return msgs


def main():
    queue, posted = load(QUEUE), load(POSTED)
    today, oldest, keep = day(0), day(MAX_AGE_DAYS), day(KEEP_DAYS)
    decks, rejected = [], []
    for id_ in sorted(queue):
        if posted.get(id_) or not re.match(r"^\d{8}-", id_):
            continue
        b = id_[:8]
        if b < oldest:
            continue
        e = queue[id_] or {}
        code, img = s(e.get("code")), s(e.get("img"))
        photo = (f"https://www.pokemon-card.com/deck/deckView.php/deckID/{code}.png" if CODE_RE.match(code)
                 else img if img.startswith(IMG_OK) else "")
        backup = img if img.startswith(IMG_OK) and img != photo else ""
        pax = e.get("pax")
        d = {"id": id_, "bucket": b, "event": s(e.get("event")), "format": s(e.get("format")) or "Expanded",
             "region": s(e.get("region")), "place": s(e.get("place")) or "1st",
             "pax": pax if isinstance(pax, int) and pax > 0 else None, "player": s(e.get("player")),
             "deck": s(e.get("deck")), "photo": photo, "matchups": s(e.get("matchups")),
             "source": s(e.get("source")), "matchups_source": s(e.get("matchups_source")),
             "archetype": s(e.get("archetype")) or s(e.get("deck")), "date_note": s(e.get("date_note")), "backup": backup}
        missing = [n for n, bad in (("future date", b > today), ("event", not d["event"]), ("deck", not d["deck"]),
                                    ("decklist", not d["photo"]), ("format", d["format"] not in FORMATS),
                                    ("source", not d["source"].startswith("https://"))) if bad]
        if missing:
            rejected.append(f"{id_}: {', '.join(missing)}")
            continue
        decks.append(d)
    decks = decks[:MAX_PER_RUN]
    print(f"queue: {len(decks)} lists to post; rejected: {rejected or 'none'}")
    if not decks:
        return
    if not DRY:
        rec = {i: 1 for i in posted if i[:8] >= keep}
        rec.update({d["id"]: 1 for d in decks})
        POSTED.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n")
        os.system('git config user.name "tpci-tracker"; git config user.email "tpci-tracker@users.noreply.github.com"; '
                  f"git add {POSTED} && git commit -qm 'Expanded queue posted' && "
                  "(git pull -q --rebase origin main && git push -q origin main || "
                  "(sleep 5 && git pull -q --rebase origin main && git push -q origin main)) || exit 1") == 0 or \
            exit("could not save posted state; stopping so nothing posts twice")
    base = {"chat_id": CHAT_ID, "message_thread_id": THREAD_ID}
    for k, m in enumerate(build(decks)):
        if DRY:
            print("--- DRY album\n" + "\n".join(p for p, _ in m["photos"]) + "\n" + m["caption"] + ("\n[then text]\n" + m["text"] if m["text"] else "") + "\n")
            continue
        if k:
            time.sleep(8)
        files = {}
        for i, (url, backup) in enumerate(m["photos"]):
            files[f"p{i}"] = (f"p{i}.png", fetch_image(url, backup))
        if len(files) == 1:
            first = tg("sendPhoto", dict(base, photo="attach://p0", caption=m["caption"]), files)["message_id"]
        else:
            media = [dict({"type": "photo", "media": f"attach://p{i}"}, **({"caption": m["caption"]} if i == 0 else {})) for i in range(len(files))]
            first = tg("sendMediaGroup", dict(base, media=json.dumps(media)), files)[0]["message_id"]
        if m["text"]:
            tg("sendMessage", dict(base, text=m["text"], disable_web_page_preview="true",
                                   reply_parameters=json.dumps({"message_id": first})))
        print(f"sent album of {len(files)}")


def fetch_image(url, backup=""):
    """Downloads the decklist image here, so Telegram never has to fetch it itself."""
    for u in [x for x in (url, backup) if x]:
        for _ in range(3):
            try:
                r = requests.get(u, timeout=60, headers={"User-Agent": "Mozilla/5.0"})
                if r.ok and r.content[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1", b"\xff\xd8\xff\xdb") or (r.ok and r.headers.get("content-type", "").startswith("image/")):
                    return r.content
            except requests.RequestException:
                pass
            time.sleep(3)
    raise RuntimeError(f"could not download decklist image {url}")


if __name__ == "__main__":
    main()
