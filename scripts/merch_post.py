"""Pokemon physical merch alerts (plush, toys, TCG products, other goods) to topic 12590.

The trawl (a Claude scheduled task) writes state/merch_queue.json: {id: entry}
  entry = {"region": "JP" (Pokemon Center Japan) | "SG" | "OTHER" (other shops and countries),
           "tcg": true for any trading card product or card accessory (then "pokemon_center": true is required:
           Sebastian only wants TCG products sold by official Pokemon Center stores), "also": true for a Singapore item that is not from Pokemon Center Singapore itself, "kind": "NEW"|"RESTOCK"|"LOTTERY"|"LOTTERY RESTOCK"|"PREORDER"|"SINGAPORE"|"UPDATE", "title": str, "shop": str,
           "items": [{"name": str, "price": number|null, "cur": "JPY"|"SGD"|"USD"|...}],
           "times": [{"label": str, "at": "YYYY-MM-DDTHH:MM" or "YYYY-MM-DD", "to": same or "", "tz": a key of OFFSET}],
           "images": [https photo url, or a file saved in state/merch_img/], product photos only,
           "closes": ISO like "at" or "", "needs": [str], "links": [{"label": str, "url": str}], "source": url}
Times are converted to Singapore time and prices to S$ here, never by hand. Items whose "closes" has passed are skipped.
MODE=alerts posts each new entry once; MODE=weekly posts Monday's list of what is dated in that week.
Env: BOT_TOKEN, DRY_RUN=1 prints only, WEEK_OF=YYYY-MM-DD (weekly preview for the week holding that date). Writes only state/merch_posted.json, saved before each send.
"""
import datetime as dt
import html
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import requests
from PIL import Image

TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID, THREAD_ID = "-1002721945854", os.environ.get("THREAD_ID", "12590")
DRY = os.environ.get("DRY_RUN", "1") != "0"
QUEUE, POSTED = Path("state/merch_queue.json"), Path("state/merch_posted.json")
OFFSET = {"JST": 9, "KST": 9, "SGT": 8, "CST": 8, "ICT": 7}  # CST = China and Taiwan, ICT = Thailand
SYMBOL = {"JPY": "¥", "KRW": "₩", "USD": "US$", "TWD": "NT$", "CNY": "RMB ", "THB": "฿", "GBP": "£"}
SGT = dt.timezone(dt.timedelta(hours=8))
ICON = {"NEW": "🆕 NEW RELEASE", "RESTOCK": "🔁 RESTOCK", "LOTTERY": "🎟 LOTTERY", "LOTTERY RESTOCK": "🎟 LOTTERY (RESTOCK)",
        "PREORDER": "📝 PRE-ORDER", "SINGAPORE": "🇸🇬 SINGAPORE", "UPDATE": "📢 UPDATE"}
MAX_PER_RUN = 10
esc = lambda s: html.escape(str(s), quote=False)


def load(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def rates(curs):
    out = {}
    for c in curs - {"SGD"}:
        try:
            j = requests.get(f"https://open.er-api.com/v6/latest/{c}", timeout=30).json()
            out[c] = float(j["rates"]["SGD"])
        except Exception as e:  # noqa: BLE001
            print("rate failed", c, e)
    return out


def parse(s, tz):
    """(Singapore datetime or plain date, has_time)."""
    if "T" in s:
        d = dt.datetime.strptime(s, "%Y-%m-%dT%H:%M").replace(tzinfo=dt.timezone(dt.timedelta(hours=OFFSET[tz])))
        return d.astimezone(SGT), True
    return dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=SGT), False


def clock(d):
    return d.strftime("%I:%M%p").lstrip("0").lower().replace(":00", "")


def show(s, tz):
    d, timed = parse(s, tz)
    day = f"{d:%a} {d.day} {d:%b}" + (f" {d.year}" if abs((d - dt.datetime.now(SGT)).days) > 200 else "")
    return f"{day}, {clock(d)} SGT" if timed else day


def price(it, fx):
    p, c = it.get("price"), it.get("cur", "JPY")
    if not p:
        return "price not announced"
    if c == "SGD":
        return f"S${p:,.2f}"
    raw = SYMBOL.get(c, c + " ") + (f"{p:,.0f}" if p == int(p) else f"{p:,.2f}")
    sgd = p * fx.get(c, 0)
    return raw + ((f" (~S${sgd:,.0f})" if sgd >= 10 else f" (~S${sgd:,.2f})") if sgd else "")


def render(e, fx):
    out = [f"<b>{ICON.get(e['kind'], '🆕 NEW')}</b>", f"<b>{esc(e['title'])}</b>", f"🏬 {esc(e['shop'])}", ""]
    items = e.get("items") or []
    prices = {(i.get("price"), i.get("cur", "JPY")) for i in items}
    if len(items) > 1 and len(prices) == 1:
        out.append(f"💰 <b>{price(items[0], fx)}</b> each: " + ", ".join(esc(i["name"]) for i in items))
    else:
        out += [f"💰 {esc(i['name'])}: <b>{price(i, fx)}</b>" for i in items]
    for t in e.get("times") or []:
        txt = show(t["at"], t.get("tz", "JST")) + (f" to {show(t['to'], t.get('tz', 'JST'))}" if t.get("to") else "")
        out.append(f"🗓 {esc(t['label'])}: <b>{txt}</b>")
    if e.get("closes"):
        out.append(f"⏰ Cut-off: <b>{show(e['closes'], e.get('closes_tz', 'JST'))}</b>")
    if e.get("needs"):
        out += ["", "<b>What you need</b>"] + [f"• {esc(n)}" for n in e["needs"]]
    links = [l for l in e.get("links") or [] if l["url"].startswith("https://")]
    out += [""] + [f'🔗 <a href="{html.escape(l["url"])}">{esc(l["label"])}</a>' for l in links]
    if any(i.get("price") and i.get("cur", "JPY") in fx for i in items):
        out += ["", "<i>S$ is approximate at today's rate, before shipping, GST or proxy fees.</i>"]
    return "\n".join(out).strip()


def problems(id_, e):
    bad = [k for k in ("kind", "title", "shop") if not e.get(k)]
    if not [l for l in e.get("links") or [] if str(l.get("url", "")).startswith("https://")]:
        bad.append("link")
    if e.get("region") not in ("JP", "SG", "OTHER"):
        bad.append("region")
    if not isinstance(e.get("tcg"), bool):
        bad.append("tcg true/false")
    elif e["tcg"] and e.get("pokemon_center") is not True:
        bad.append("TCG product not sold by an official Pokemon Center")
    if e.get("kind") not in ICON:
        bad.append("kind value")
    return bad


def save(posted, msg):
    POSTED.write_text(json.dumps(posted, indent=1, sort_keys=True) + "\n")
    for c in (["git", "config", "user.name", "tpci-tracker"], ["git", "config", "user.email", "tpci-tracker@users.noreply.github.com"],
              ["git", "add", str(POSTED)]):
        subprocess.run(c, check=True)
    if subprocess.run(["git", "diff", "--cached", "--quiet"]).returncode == 0:
        return  # already saved (for example, the same forecast posted again after a new entry)
    subprocess.run(["git", "commit", "-qm", msg], check=True)
    for _ in range(4):
        if subprocess.run("git pull -q --rebase origin main && git push -q origin main", shell=True).returncode == 0:
            return
        time.sleep(4)
    sys.exit("could not save posted state; stopping so nothing posts twice")


REGIONS = [("JP", "1️⃣ 🇯🇵 Pokémon Center Japan"), ("SG", "2️⃣ 🇸🇬 Pokémon Center Singapore"),
           ("OTHER", "3️⃣ 🌏 Other overseas merchandise")]


def place(e, monday):
    """'week', 'later' or None, plus the date to sort by."""
    sunday, spans = monday + dt.timedelta(days=6), []
    for t in e.get("times") or []:
        tz = t.get("tz", "JST")
        a = parse(t["at"], tz)[0].date()
        spans.append((a, parse(t["to"], tz)[0].date() if t.get("to") else a))
    if e.get("closes"):
        c = parse(e["closes"], e.get("closes_tz", "JST"))[0].date()
        spans.append((c, c))
    # A one-day launch stays listed for three days, so weekend launches reach Monday's list.
    live = [a for a, z in spans if a <= sunday and max(z, a + dt.timedelta(days=3)) >= monday]
    if live:
        return "week", min(live)
    ahead = [a for a, _ in spans if sunday < a <= monday + dt.timedelta(days=34)]
    return ("later", min(ahead)) if ahead else (None, None)


def card(e, fx, monday):
    url = next(l["url"] for l in e["links"] if l["url"].startswith("https://"))
    out = [f'• <a href="{html.escape(url)}"><b>{esc(e["title"])}</b></a>', f"   🏬 {esc(e['shop'])}"]
    items = e.get("items") or []
    if items and all(not i.get("price") for i in items):
        out.append("   💰 Price not announced")
    elif len(items) > 1 and len({(i.get("price"), i.get("cur", "JPY")) for i in items}) == 1:
        out.append(f"   💰 {price(items[0], fx)} each")
    elif len(items) == 1:
        out.append(f"   💰 {price(items[0], fx)}")
    else:
        out += [f"   💰 {esc(i['name'])}: {price(i, fx)}" for i in items]
    ends = set()
    for t in e.get("times") or []:
        tz = t.get("tz", "JST")
        end = parse(t.get("to") or t["at"], tz)[0].date()
        if end < monday - dt.timedelta(days=3):
            continue
        ends.add(t.get("to"))
        out.append(f"   🗓 {esc(t['label'])}: {show(t['at'], tz)}" + (f" to {show(t['to'], tz)}" if t.get("to") else ""))
    if e.get("closes") and e["closes"] not in ends:
        out.append(f"   ⏰ Cut-off: {show(e['closes'], e.get('closes_tz', 'JST'))}")
    out += [f"   ✅ {esc(n)}" for n in e.get("needs") or []]
    return "\n".join(out)


def seen_len(text):
    """Length as Telegram counts it: after the formatting tags are read, in UTF-16 units."""
    return len(html.unescape(re.sub(r"<[^>]+>", "", text)).encode("utf-16-le")) // 2


def weekly(queue, fx, monday):
    """[(caption, photos)]: at least one post per part; a long part is split so photos stay beside their text."""
    sunday, posts = monday + dt.timedelta(days=6), []
    title = f"🗓 <b>Weekly Pokémon merch update: {monday.day} {monday:%b} to {sunday.day} {sunday:%b}</b>"
    foot = "<i>S$ is approximate at today's rate, before shipping, GST or proxy fees. Tap a name for its page.</i>"
    for code, head in REGIONS:
        got, own = {"week": [], "later": []}, False
        for id_, e in queue.items():
            where, when = place(e, monday)
            if e.get("region", "OTHER") == code and where:
                got[where].append((when, id_, card(e, fx, monday), e.get("images") or []))
                own = own or not e.get("also")
        text, pics = (title + "\n\n" if code == "JP" else "") + f"<b>{head}</b>", []
        if not own:
            text += "\nNo news this week."
        for key, label in (("week", "This week" if own else "Also in Singapore this week"),
                           ("later", "Coming up" if own else "Also in Singapore, coming up")):
            # Overseas Pokemon Centers come before other shops and makers.
            rows = sorted(got[key], key=lambda x: (queue[x[1]].get("pokemon_center") is not True, x[0], x[1]))
            if not rows and own and key == "week":
                text += "\n\n<u>This week</u>\nNo news."
            for n, (_, _, body, imgs) in enumerate(rows):
                add = (f"<u>{label}</u>\n" if n == 0 else "") + body
                if pics and (seen_len(text + add) > 960 - (seen_len(foot) if code == "OTHER" else 0) or len(pics) + len(imgs) > 10):
                    posts.append((text, pics))
                    text, pics = f"<b>{head}</b> (continued)", []
                    add = f"<u>{label}</u>\n" + body
                text, pics = text + "\n\n" + add, pics + imgs[:4]
        posts.append((text, pics))
    posts[-1] = (posts[-1][0] + "\n\n" + foot, posts[-1][1])
    return posts


def photo(src):
    """JPEG bytes of a product photo, or None."""
    try:
        if src.startswith("https://"):
            r = requests.get(src, timeout=40, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/126 Safari/537.36"})
            r.raise_for_status()
            raw = r.content
        else:
            path = Path("state/sets_img" if "sets_img" in src else "state/merch_img") / Path(src).name
            raw = path.read_bytes()
        im = Image.open(io.BytesIO(raw)).convert("RGBA")
        if min(im.size) < 150:
            raise ValueError(f"too small {im.size}")
        flat = Image.new("RGB", im.size, "white")
        flat.paste(im, mask=im.getchannel("A"))
        flat.thumbnail((1600, 1600))
        out = io.BytesIO()
        flat.save(out, "JPEG", quality=90)
        print("photo ok", flat.size, src[-70:])
        return out.getvalue()
    except Exception as e:  # noqa: BLE001
        print("photo skipped", src[-90:], type(e).__name__, str(e)[:100])
        return None


def post(text, images, preview=None):
    """An album with the text as its caption; plain text if there are no usable photos."""
    pics = [p for p in (photo(i) for i in images[:10]) if p]
    if DRY:
        return print(f"--- DRY {len(pics)} photos, {seen_len(text)} characters\n{text}\n")
    if not pics:
        return send(text, preview)
    fits = seen_len(text) <= 1024
    cap = {"caption": text if fits else text.split("\n\n")[0], "parse_mode": "HTML"}
    data = {"chat_id": CHAT_ID, "message_thread_id": THREAD_ID}
    if len(pics) == 1:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendPhoto", data={**data, **cap}, files={"photo": ("p.jpg", pics[0])}, timeout=120).json()
    else:
        media = [{"type": "photo", "media": f"attach://p{i}", **(cap if i == 0 else {})} for i in range(len(pics))]
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMediaGroup", data={**data, "media": json.dumps(media)},
                          files={f"p{i}": (f"p{i}.jpg", b) for i, b in enumerate(pics)}, timeout=180).json()
    got = r.get("result") or []
    ids = [m.get("message_id") for m in (got if isinstance(got, list) else [got])]
    print("album sent", r.get("ok"), len(pics), ids, r.get("description", ""))
    time.sleep(5)
    if not r.get("ok") or not fits:
        return send(text, None if r.get("ok") else preview)
    return True


def send(text, preview=None):
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", timeout=60, json={
        "chat_id": CHAT_ID, "message_thread_id": int(THREAD_ID), "text": text[:4096], "parse_mode": "HTML",
        "link_preview_options": {"url": preview, "prefer_large_media": True} if preview else {"is_disabled": True}}).json()
    print("sent", r.get("ok"), (r.get("result") or {}).get("message_id"), r.get("description", ""))
    time.sleep(4)
    return bool(r.get("ok"))


def main_weekly():
    queue = {k: e for k, e in load(QUEUE).items() if not problems(k, e)}
    day = dt.date.fromisoformat(os.environ["WEEK_OF"]) if os.environ.get("WEEK_OF") else dt.datetime.now(SGT).date()
    monday = day - dt.timedelta(days=day.weekday())
    fx = rates({i.get("cur", "JPY") for e in queue.values() for i in e.get("items") or []})
    msgs, posted, key = weekly(queue, fx, monday), load(POSTED), f"weekly-{monday}"
    old = os.environ.get("REPLACE", "")
    if DRY:
        for text, imgs in msgs:
            post(text, imgs)
        return
    if (key in posted and not old) or not TOKEN:
        return print("weekly already sent" if key in posted else "MERCH_BOT_TOKEN is not set yet; nothing sent")
    posted[key] = dt.datetime.now(SGT).isoformat(timespec='minutes')
    save(posted, "Merch weekly list sent")
    if all([post(text, imgs) for text, imgs in msgs]) and old.isdigit():
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/deleteMessage", json={"chat_id": CHAT_ID, "message_id": int(old)}, timeout=60).json()
        print("old post removed", r.get("ok"), r.get("description", ""))


def main():
    queue, posted, now = load(QUEUE), load(POSTED), dt.datetime.now(SGT)
    todo = []
    for id_, e in queue.items():
        if id_ in posted:
            continue
        bad = problems(id_, e)
        if bad:
            print(f"rejected {id_}: {bad}")
            continue
        if e.get("closes"):
            d, timed = parse(e["closes"], e.get("closes_tz", "JST"))
            if (d if timed else d + dt.timedelta(days=1)) < now:
                print(f"closed already, skipped: {id_}")
                continue
        todo.append((id_, e))
    fx = rates({i.get("cur", "JPY") for _, e in todo for i in e.get("items") or []})
    print(f"{len(todo)} to post; rates {fx}")
    if not DRY and not TOKEN:
        print("MERCH_BOT_TOKEN is not set yet; nothing sent")
        return
    for id_, e in todo[:MAX_PER_RUN]:
        text = render(e, fx)
        if DRY:
            print("--- DRY", id_)
            post(text, e.get("images") or [])
            continue
        posted[id_] = now.date().isoformat()
        save(posted, "Merch alert sent")
        first = next(l["url"] for l in e["links"] if l["url"].startswith("https://"))
        print(id_, end=" ")
        post(text, e.get("images") or [], first)


if __name__ == "__main__":
    main_weekly() if os.environ.get("MODE") == "weekly" else main()
