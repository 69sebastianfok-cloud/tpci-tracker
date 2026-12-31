"""New Pokemon TCG sets and cards (Japanese first, plus English-exclusive cards) to topic 67441, as @PokecenTracker_Bot.

The 6am trawl (a Claude scheduled task) writes two files:
state/sets_queue.json: {id: entry}
  entry = {"kind": "SET"|"CARDS"|"UPDATE", "title": str, "summary": str (one or two sentences, own words),
           "facts": [{"label": str, "text": str}],
           "cards": [{"name": str, "text": [str, ...]}] with effects in English; leave [] when an article shows more than 20 cards,
           "links": [{"label", "url"}] (https), "images": [file in state/sets_img/ or https photo url] (max 10), "source": str}
state/sets_forecast.json: {"sets": [{"name", "status": "official"|"reported"|"forecast", "japan": str, "english": str,
           "english_date": "YYYY-MM-DD" or "", "note": str}], "notes": [str]}
Each entry posts once as an album; the forecast follows as its own message whenever there is news or the forecast changed.
The legal date is worked out here, never by hand: the second Friday after the English release (Play! Pokemon TCG Tournament Handbook).
Env: BOT_TOKEN, DRY_RUN=1 prints only. Writes only state/sets_posted.json, saved before sending.
"""
import datetime as dt
import hashlib
import html
import json
import os
import sys
from pathlib import Path

import requests

os.environ["THREAD_ID"] = "67441"
import merch_post as m  # noqa: E402  (shared photo, album and send helpers)

m.POSTED = Path("state/sets_posted.json")
QUEUE, FORECAST = Path("state/sets_queue.json"), Path("state/sets_forecast.json")
HEAD = {"SET": "🃏 NEW SET", "CARDS": "✨ NEW CARDS", "UPDATE": "📢 SET UPDATE"}
MARK = {"official": "✅ Official", "reported": "🟡 Reported, not official yet", "forecast": "🔮 Forecast"}
MAX_PER_RUN, BOT = 8, "PokecenTracker_Bot"
esc = m.esc


def day(d):
    return f"{d:%a} {d.day} {d:%b} {d.year}"


def legal(release):
    """Second Friday after the release day."""
    first = release + dt.timedelta(days=(4 - release.weekday() - 1) % 7 + 1)
    return first + dt.timedelta(days=7)


def bad(e):
    out = [k for k in ("title", "summary", "source") if not e.get(k)] + ([] if e.get("kind") in HEAD else ["kind"])
    if not [l for l in e.get("links") or [] if str(l.get("url", "")).startswith("https://")]:
        out.append("link")
    if len(e.get("cards") or []) > 20:
        out.append("more than 20 cards: link the article instead")
    return out


def render(e):
    out = [f"<b>{HEAD[e['kind']]}: {esc(e['title'])}</b>", "", esc(e["summary"])]
    if e.get("facts"):
        out += [""] + [f"• {esc(f['label'])}: <b>{esc(f['text'])}</b>" for f in e["facts"]]
    for c in e.get("cards") or []:
        out += ["", f"<b>{esc(c['name'])}</b>"] + [esc(t) for t in c.get("text") or []]
    out += [""] + [f'🔗 <a href="{html.escape(l["url"])}">{esc(l["label"])}</a>' for l in e["links"] if l["url"].startswith("https://")]
    return "\n".join(out + ["", f"<i>Source: {esc(e['source'])}</i>"])


def forecast(f, today):
    out = ["<b>🔮 Upcoming sets and when we can play them</b>"]
    for s in f["sets"]:
        when = dt.date.fromisoformat(s["english_date"]) if s.get("english_date") else None
        if when and legal(when) < today:
            continue
        out += ["", f"<b>{esc(s['name'])}</b>", MARK[s["status"]], f"🇯🇵 Japan: {esc(s['japan'])}", f"🌏 English: {esc(s['english'])}"]
        out.append(f"⚖️ Expected legal in Singapore: <b>{day(legal(when)) if when else 'about 2 weeks after the English release'}</b>")
        if s.get("note"):
            out.append(f"<i>{esc(s['note'])}</i>")
    out += ["", "<b>Good to know</b>"] + [f"• {esc(n)}" for n in f.get("notes") or []]
    return "\n".join(out)


def send_text(text):
    """Split on blank lines so nothing is cut at Telegram's limit."""
    part = ""
    for block in text.split("\n\n"):
        if part and m.seen_len(part + "\n\n" + block) > 3900:
            m.send(part)
            part = ""
        part = f"{part}\n\n{block}" if part else block
    m.send(part)


def main():
    queue, posted, now = m.load(QUEUE), m.load(m.POSTED), dt.datetime.now(m.SGT)
    todo = []
    for id_, e in queue.items():
        if id_ in posted:
            continue
        if bad(e):
            print(f"rejected {id_}: {bad(e)}")
            continue
        todo.append((id_, e))
    f = m.load(FORECAST)
    text = forecast(f, now.date()) if f.get("sets") else ""
    mark = hashlib.sha256(json.dumps(f, sort_keys=True).encode()).hexdigest()[:16]
    show = bool(text) and (bool(todo) or posted.get("_forecast") != mark)
    print(f"{len(todo)} to post; forecast {'yes' if show else 'no'}")
    if not todo and not show:
        return
    if not m.DRY:
        who = requests.get(f"https://api.telegram.org/bot{m.TOKEN}/getMe", timeout=30).json().get("result", {}).get("username", "")
        if who.lower() != BOT.lower():
            sys.exit(f"token belongs to @{who}, not @{BOT}; nothing sent")
        print("posting as", who)
    for id_, e in todo[:MAX_PER_RUN]:
        pics = [f"state/sets_img/{Path(i).name}" if not i.startswith("https://") else i for i in e.get("images") or []]
        if not m.DRY:
            posted[id_] = now.date().isoformat()
            m.save(posted, "New set post sent")
        print(id_, end=" ")
        body = render(e)
        if m.seen_len(body) <= 1024:
            m.post(body, pics)
        else:
            if pics:
                m.post(f"<b>{HEAD[e['kind']]}: {esc(e['title'])}</b>", pics)
            print(body) if m.DRY else send_text(body)
    if show:
        if m.DRY:
            return print(text)
        posted["_forecast"] = mark
        m.save(posted, "Set forecast sent")
        send_text(text)


if __name__ == "__main__":
    main()
