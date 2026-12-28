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
QUEUE = Path("state/expanded_queue.json")
POSTED = Path("state/expanded_queue_posted.json")
MAX_AGE_DAYS, KEEP_DAYS, MAX_PER_RUN = 14, 45, 30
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


def tg(method, data):
    for _ in range(4):
        j = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", data=data, timeout=90).json()
        if j.get("ok"):
            return j["result"]
        if j.get("error_code") == 429:
            time.sleep(int(j.get("parameters", {}).get("retry_after", 10)) + 1)
            continue
        raise RuntimeError(f"{method}: {j.get('error_code')} {j.get('description')}")
    raise RuntimeError(f"{method}: rate limited")


def caption_for(d):
    date = f"{MONTHS[int(d['bucket'][4:6]) - 1]} {int(d['bucket'][6:8])}"
    pax = f" of {d['pax']} players" if d["pax"] else " (pax not stated)"
    lines = [f"🏆 {d['event']} · {date}" + (f" · {d['region']}" if d["region"] else ""),
             f"Format: {d['format']}", f"Deck: {d['deck']}",
             f"Results: {d['place']}{pax}" + (f", player {d['player']}" if d["player"] else "")]
    if d["matchups"]:
        lines += ["Matchups:", d["matchups"]]
        if d["matchups_source"] and d["matchups_source"] != d["source"]:
            lines.append(f"Matchups from: {d['matchups_source']}")
    lines.append(d["source"])
    return "\n".join(lines)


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
        pax = e.get("pax")
        d = {"id": id_, "bucket": b, "event": s(e.get("event")), "format": s(e.get("format")) or "Expanded",
             "region": s(e.get("region")), "place": s(e.get("place")) or "1st",
             "pax": pax if isinstance(pax, int) and pax > 0 else None, "player": s(e.get("player")),
             "deck": s(e.get("deck")), "photo": photo, "matchups": s(e.get("matchups")),
             "source": s(e.get("source")), "matchups_source": s(e.get("matchups_source"))}
        missing = [n for n, bad in (("future date", b > today), ("event", not d["event"]), ("deck", not d["deck"]),
                                    ("decklist", not d["photo"]), ("format", d["format"] not in ("Expanded", "GLC")),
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
    for k, d in enumerate(decks):
        cap = caption_for(d)
        if DRY:
            print(f"--- DRY sendPhoto {d['photo']}\n{cap}\n")
            continue
        if k:
            time.sleep(6)
        if len(cap) <= 1024:
            tg("sendPhoto", dict(base, photo=d["photo"], caption=cap))
        else:
            first = cap.split("\nMatchups:")[0]
            m = tg("sendPhoto", dict(base, photo=d["photo"], caption=first[:1024]))
            tg("sendMessage", dict(base, text=cap[:4096], disable_web_page_preview="true",
                                   reply_parameters=json.dumps({"message_id": m["message_id"]})))
        print(f"sent {d['id']}")


if __name__ == "__main__":
    main()
