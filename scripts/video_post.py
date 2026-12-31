"""New deck videos from the chosen YouTube channels (state/video_channels.json) to topic 11691.

English channels post as @TPCiCircuit_Bot ("TPCi Format Video"), Japanese ones as @JapanTCG_Bot ("Japan Format Video").
MODE=list prints each channel's uploads of the last HOURS hours from YouTube's public feed (no Shorts). The daily check reads that,
keeps only videos that showcase a deck, and saves them in state/videos_queue.json:
  {video id: {"circuit": "EN"|"JP", "channel": a name from video_channels.json, "title": English title, "original": Japanese title or "",
              "deck": str, "about": one or two sentences in our own words, "published": "YYYY-MM-DD", "code": official Japanese deck code or "", "note": optional caution}}
MODE=post sends each saved video once, with its thumbnail. Env: TPCI_TOKEN, JAPAN_TOKEN, DRY_RUN=1 prints only.
Writes only state/videos_posted.json, saved before each send.
"""
import datetime as dt
import html
import io
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import requests
from PIL import Image

os.environ["THREAD_ID"] = "11691"
import merch_post as m  # noqa: E402  (shared save helper and settings)

m.POSTED = Path("state/videos_posted.json")
CHANNELS = json.loads(Path("state/video_channels.json").read_text(encoding="utf-8"))
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/126 Safari/537.36"}
NS = {"a": "http://www.w3.org/2005/Atom", "m": "http://search.yahoo.com/mrss/", "y": "http://www.youtube.com/xml/schemas/2015"}
BOT = {"EN": ("TPCI_TOKEN", "TPCiCircuit_Bot"), "JP": ("JAPAN_TOKEN", "JapanTCG_Bot")}
HEAD = {"EN": "🌏 TPCi Format Video", "JP": "🇯🇵 Japan Format Video"}
MAX_PER_RUN = 12


def listing(hours):
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)
    done = set(m.load(Path("state/videos_queue.json"))) | set(m.load(m.POSTED))
    for circuit, chans in CHANNELS.items():
        for name, cid in chans.items():
            print(f"## {circuit} {name}")
            try:
                r = requests.get("https://www.youtube.com/feeds/videos.xml", params={"channel_id": cid}, headers=UA, timeout=30)
                r.raise_for_status()
                for e in ET.fromstring(r.content).findall("a:entry", NS):
                    when, link = dt.datetime.fromisoformat(e.findtext("a:published", namespaces=NS)), e.find("a:link", NS).get("href")
                    vid = e.findtext("y:videoId", namespaces=NS)
                    if when < since or "/shorts/" in link or vid in done:
                        continue
                    about = re.sub(r"\s+", " ", e.findtext("m:group/m:description", default="", namespaces=NS))
                    print(f"VIDEO {vid} | {when.astimezone(m.SGT):%Y-%m-%d %H:%M} | {e.findtext('a:title', namespaces=NS)}\n    {about[:500]}")
            except Exception as ex:  # noqa: BLE001
                print("FEED FAILED", type(ex).__name__, str(ex)[:120])


def thumbnail(vid):
    for size in ("maxresdefault", "sddefault", "hqdefault"):
        r = requests.get(f"https://i.ytimg.com/vi/{vid}/{size}.jpg", headers=UA, timeout=30)
        if r.ok and len(r.content) > 3000:
            im = Image.open(io.BytesIO(r.content)).convert("RGB")
            w, h = im.size
            if h / w > 0.6:  # the smaller sizes carry black bars above and below
                cut = (h - w * 9 // 16) // 2
                im = im.crop((0, cut, w, h - cut))
            out = io.BytesIO()
            im.save(out, "JPEG", quality=92)
            return out.getvalue()
    return None


def render(vid, e):
    x = {k: html.escape(str(e.get(k) or ""), quote=False) for k in ("title", "original", "deck", "about", "channel", "note")}
    d = dt.date.fromisoformat(e["published"])
    out = [f"<b>{HEAD[e['circuit']]}</b>", "", f"<b>{x['title']}</b>"] + ([f"<i>{x['original']}</i>"] if x["original"] else [])
    out += ["", f"🃏 Deck: <b>{x['deck']}</b>", f"📺 {x['channel']}, {d.day} {d:%b %Y}", "", x["about"]]
    if re.fullmatch(r"[A-Za-z0-9]{6}-[A-Za-z0-9]{6}-[A-Za-z0-9]{6}", str(e.get("code") or "")):
        out += ["", f'📋 <a href="https://www.pokemon-card.com/deck/result.html/deckID/{e["code"]}">Decklist</a>']
    out += ([f"⚠️ {x['note']}"] if x["note"] else []) + ["", f'▶️ <a href="https://www.youtube.com/watch?v={vid}">Watch on YouTube</a>']
    return "\n".join(out)


def bad(vid, e):
    out = [k for k in ("title", "deck", "about", "published") if not e.get(k)]
    if e.get("channel") not in CHANNELS.get(e.get("circuit"), {}):
        out.append("channel")
    return out + ([] if re.fullmatch(r"[\w-]{11}", vid) else ["video id"])


def main():
    queue, posted = m.load(Path("state/videos_queue.json")), m.load(m.POSTED)
    todo = []
    for vid, e in queue.items():
        if vid in posted:
            continue
        if bad(vid, e):
            print("rejected", vid, bad(vid, e))
            continue
        todo.append((vid, e))
    todo.sort(key=lambda t: (t[1]["circuit"], t[1]["published"]))
    print(f"{len(todo)} to post")
    tokens = {}
    for circuit in {e["circuit"] for _, e in todo} if not m.DRY else ():
        env, name = BOT[circuit]
        who = requests.get(f"https://api.telegram.org/bot{os.environ.get(env, '')}/getMe", timeout=30).json().get("result", {}).get("username", "")
        if who.lower() != name.lower():
            sys.exit(f"{env} belongs to @{who}, not @{name}; nothing sent")
        tokens[circuit] = os.environ[env]
    for vid, e in todo[:MAX_PER_RUN]:
        text, pic = render(vid, e), thumbnail(vid)
        if m.DRY:
            print("--- DRY", vid, "thumbnail", bool(pic), m.seen_len(text), "characters\n" + text)
            continue
        if not pic:
            print("no thumbnail yet, left for the next run:", vid)
            continue
        posted[vid] = dt.datetime.now(m.SGT).date().isoformat()
        m.save(posted, "Deck video posted")
        r = requests.post(f"https://api.telegram.org/bot{tokens[e['circuit']]}/sendPhoto", timeout=120, files={"photo": ("t.jpg", pic)},
                          data={"chat_id": m.CHAT_ID, "message_thread_id": m.THREAD_ID, "caption": text, "parse_mode": "HTML"}).json()
        print("video sent", r.get("ok"), BOT[e["circuit"]][1], (r.get("result") or {}).get("message_id"), r.get("description", ""), e["title"])


if __name__ == "__main__":
    listing(float(os.environ.get("HOURS") or 26)) if os.environ.get("MODE") == "list" else main()
