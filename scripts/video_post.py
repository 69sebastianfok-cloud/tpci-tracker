"""New deck videos from the chosen YouTube channels (state/video_channels.json) to topic 11691.

English channels post as @TPCiCircuit_Bot ("TPCi Format Video"), Japanese ones as @JapanTCG_Bot ("Japan Format Video").
MODE=list prints each channel's uploads of the last HOURS hours from YouTube's public feed (no Shorts). The daily check reads that,
keeps only videos that showcase a deck, and saves them in state/videos_queue.json:
  {video id: {"circuit": "EN"|"JP", "channel": a name from video_channels.json, "title": English title, "original": Japanese title or "",
              "deck": str, "about": one or two sentences in our own words, "published": "YYYY-MM-DD", "code": official Japanese deck code of the featured deck or "", "note": optional caution,
              "lists": optional other published decklists from the same video, at most 3:
                       [{"deck": str, "code": Japanese deck code}] or [{"deck": str, "text": "4 Name SET 12" lines, 60 cards}]}}
Decklists go in the same album, after the thumbnail: the official picture for a deck code, our own card grid for a text list.
AzulGG's lists are looked up by themselves in his site's feed (azul.gg), where each list embeds its video.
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
from PIL import Image, ImageDraw, ImageFont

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
                    for c in re.finditer(CODE, about):
                        print(f"    DECK CODE {c.group()} after: {about[max(0, c.start() - 60):c.start()]}")
            except Exception as ex:  # noqa: BLE001
                print("FEED FAILED", type(ex).__name__, str(ex)[:120])


CODE = r"[A-Za-z0-9]{6}-[A-Za-z0-9]{6}-[A-Za-z0-9]{6}"
CARD = re.compile(r"^(\d{1,2}) (.+?) ([A-Z][A-Z0-9-]{1,5}) (\d{1,3})$")


def azul_list(vid):
    """The decklist AzulGG published with this video, from his site's public feed."""
    try:
        r = requests.get("https://azul.gg/blogs/decklists.atom", headers=UA, timeout=30)
        r.raise_for_status()
        for e in ET.fromstring(r.content).findall("a:entry", NS):
            body = e.findtext("a:content", default="", namespaces=NS)
            if vid in body:
                text = html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<br\s*/?>|</p>|</li>|</div>", "\n", body))).replace("\xa0", " ")
                return [{"deck": re.split(r" [-\u2013] ", e.findtext("a:title", namespaces=NS))[0], "text": text}]
    except Exception as ex:  # noqa: BLE001
        print("azul.gg not read:", type(ex).__name__, str(ex)[:100])
    return []


def grid(text):
    """A text list as one picture. None unless all 60 cards are there, so a partial list is never shown."""
    cards = [(int(x[1]), x[3], int(x[4])) for x in (CARD.match(re.sub(r"\s+", " ", l).strip()) for l in text.splitlines()) if x]
    if sum(c[0] for c in cards) != 60:
        print("list has", sum(c[0] for c in cards), "cards, not 60; left out")
        return None
    w, h, cols, gap = 230, 321, 7 if len(cards) > 20 else 6, 10
    rows = -(-len(cards) // cols)
    sheet = Image.new("RGB", (cols * (w + gap) + gap, rows * (h + gap) + gap), "#17324d")
    d, font = ImageDraw.Draw(sheet), ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 34)
    for i, (n, code, num) in enumerate(cards):
        r = requests.get(f"https://limitlesstcg.nyc3.cdn.digitaloceanspaces.com/tpci/{code}/{code}_{num:03d}_R_EN_LG.png", headers=UA, timeout=30)
        if not r.ok:
            print("no picture for", code, num, r.status_code)
            return None
        x, y = gap + i % cols * (w + gap), gap + i // cols * (h + gap)
        sheet.paste(Image.open(io.BytesIO(r.content)).convert("RGB").resize((w, h), Image.LANCZOS), (x, y))
        d.rounded_rectangle((x + w // 2 - 32, y + h - 56, x + w // 2 + 32, y + h - 10), 12, fill="#111111", outline="white", width=3)
        d.text((x + w // 2, y + h - 33), str(n), font=font, fill="white", anchor="mm")
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=90)
    return out.getvalue()


def official(code):
    r = requests.get(f"https://www.pokemon-card.com/deck/deckView.php/deckID/{code}.png", headers=UA, timeout=60)
    try:
        im = Image.open(io.BytesIO(r.content)).convert("RGB")
    except Exception:  # noqa: BLE001
        return None
    if min(im.size) < 200:
        return None
    out = io.BytesIO()
    im.save(out, "JPEG", quality=92)
    return out.getvalue()


def decklists(vid, e):
    """[(deck name, picture)] for the published lists; a list that can't be shown in full is left out."""
    want = ([{"deck": e["deck"], "code": e["code"]}] if e.get("code") else []) + list(e.get("lists") or [])
    if not want and e["channel"] == "AzulGG":
        want = azul_list(vid)
    out = []
    for l in want[:4]:
        try:
            pic = official(l["code"]) if re.fullmatch(CODE, str(l.get("code") or "")) else grid(l["text"]) if l.get("text") else None
        except Exception as ex:  # noqa: BLE001
            print("decklist failed", type(ex).__name__, str(ex)[:100])
            pic = None
        if pic:
            out.append((l["deck"], pic))
    return out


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


def render(vid, e, shown=()):
    x = {k: html.escape(str(e.get(k) or ""), quote=False) for k in ("title", "original", "deck", "about", "channel", "note")}
    d = dt.date.fromisoformat(e["published"])
    out = [f"<b>{HEAD[e['circuit']]}</b>", "", f"<b>{x['title']}</b>"] + ([f"<i>{x['original']}</i>"] if x["original"] else [])
    out += ["", f"🃏 Deck: <b>{x['deck']}</b>", f"📺 {x['channel']}, {d.day} {d:%b %Y}", "", x["about"]]
    if re.fullmatch(r"[A-Za-z0-9]{6}-[A-Za-z0-9]{6}-[A-Za-z0-9]{6}", str(e.get("code") or "")):
        out += ["", f'📋 <a href="https://www.pokemon-card.com/deck/result.html/deckID/{e["code"]}">Decklist</a>']
    if shown:
        out += [""] + [f"🖼 Photo {i}: {html.escape(n, quote=False)} decklist" for i, n in enumerate(shown, 2)]
    out += ([f"⚠️ {x['note']}"] if x["note"] else []) + ["", f'▶️ <a href="https://www.youtube.com/watch?v={vid}">Watch on YouTube</a>']
    return "\n".join(out)


def bad(vid, e):
    out = [k for k in ("title", "deck", "about", "published") if not e.get(k)]
    if e.get("channel") not in CHANNELS.get(e.get("circuit"), {}):
        out.append("channel")
    return out + ([] if re.fullmatch(r"[\w-]{11}", vid) else ["video id"])


def main():
    queue, posted = m.load(Path("state/videos_queue.json")), m.load(m.POSTED)
    todo, only = [], (os.environ.get("ONLY") or "").split() if m.DRY else []
    for vid, e in queue.items():
        if vid not in only if only else vid in posted:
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
        pic, decks = thumbnail(vid), decklists(vid, e)
        text = render(vid, e, [n for n, _ in decks])
        if m.DRY:
            Path("out").mkdir(exist_ok=True)
            for i, p in enumerate(([pic] if pic else []) + [p for _, p in decks], 1):
                Path(f"out/{vid}-{i}.jpg").write_bytes(p)
            print("--- DRY", vid, "thumbnail", bool(pic), "decklists", [n for n, _ in decks], m.seen_len(text), "characters\n" + text)
            continue
        if not pic:
            print("no thumbnail yet, left for the next run:", vid)
            continue
        posted[vid] = dt.datetime.now(m.SGT).date().isoformat()
        m.save(posted, "Deck video posted")
        api, base = f"https://api.telegram.org/bot{tokens[e['circuit']]}/", {"chat_id": m.CHAT_ID, "message_thread_id": m.THREAD_ID}
        if decks:
            pics = [pic] + [p for _, p in decks]
            media = [{"type": "photo", "media": f"attach://p{i}", **({"caption": text, "parse_mode": "HTML"} if i == 0 else {})} for i in range(len(pics))]
            r = requests.post(api + "sendMediaGroup", timeout=180, data={**base, "media": json.dumps(media)},
                              files={f"p{i}": (f"p{i}.jpg", p) for i, p in enumerate(pics)}).json()
            num = [x["message_id"] for x in r.get("result") or []]
        else:
            r = requests.post(api + "sendPhoto", timeout=120, files={"photo": ("t.jpg", pic)}, data={**base, "caption": text, "parse_mode": "HTML"}).json()
            num = (r.get("result") or {}).get("message_id")
        print("video sent", r.get("ok"), BOT[e["circuit"]][1], num, r.get("description", ""), e["title"])


def reply_lists(pairs):
    """One-off: adds decklist pictures as a reply to a post that went out without them. pairs = "videoid:messageid ..."."""
    queue, posted = m.load(Path("state/videos_queue.json")), m.load(m.POSTED)
    for pair in pairs.split():
        vid, msg = pair.rsplit(":", 1)
        e = queue[vid]
        if vid in posted.get("_lists", []):
            continue
        env, name = BOT[e["circuit"]]
        api = f"https://api.telegram.org/bot{os.environ.get(env, '')}/"
        if requests.get(api + "getMe", timeout=30).json().get("result", {}).get("username", "").lower() != name.lower():
            sys.exit(f"{env} is not @{name}; nothing sent")
        decks = decklists(vid, e)
        if not decks:
            print("no list for", vid)
            continue
        posted.setdefault("_lists", []).append(vid)
        m.save(posted, "Decklist reply sent")
        for deck, pic in decks:
            r = requests.post(api + "sendPhoto", timeout=120, files={"photo": ("d.jpg", pic)}, data={
                "chat_id": m.CHAT_ID, "message_thread_id": m.THREAD_ID, "caption": f"🖼 {deck} decklist from this video",
                "reply_parameters": json.dumps({"message_id": int(msg), "allow_sending_without_reply": False})}).json()
            print("list sent", r.get("ok"), (r.get("result") or {}).get("message_id"), r.get("description", ""), deck)


if os.environ.get("MODE") == "reply-lists":
    reply_lists(os.environ["ONLY"])
    sys.exit()
if __name__ == "__main__":
    listing(float(os.environ.get("HOURS") or 26)) if os.environ.get("MODE") == "list" else main()
