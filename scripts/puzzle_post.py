"""New Pokemon TCG puzzles from perfection.gg to topic 67449, as @TPCiCircuit_Bot.

The daily check fills state/puzzles_queue.json: {id: {"title", "difficulty", "matchup", "goal", "about" (broad description in our own words,
no hints or solution), "link" (https), "image" (file in state/puzzle_img/, made by scripts/puzzle_card.py)}}.
perfection.gg's terms do not allow scraping or copying its puzzles, so this never reads the site and never posts its boards or solutions.
Each puzzle gets a poll as a reply (solved / still trying / need help), with names shown so members can help each other.
Both are pinned in the topic without a notification; the bot needs the admin right "Pin messages".
The first run posts an introduction. Env: BOT_TOKEN, DRY_RUN=1 prints only. Writes only state/puzzles_posted.json, saved before each send.
"""
import datetime as dt
import html
import os
import sys
from pathlib import Path

import requests

os.environ["THREAD_ID"] = "67449"
import merch_post as m  # noqa: E402  (shared save and send helpers)

m.POSTED = Path("state/puzzles_posted.json")
BOT = "TPCiCircuit_Bot"
INTRO = """<b>🧩 Welcome to the puzzle corner!</b>

I'll post here when a new Pokémon TCG puzzle is out on <a href="https://www.perfection.gg/challenges">perfection.gg</a>, the free puzzle site by 2019 World Champion Henry Brand.

<b>Why puzzles?</b>
They're a quick way to practise sequencing, prize mapping and spotting a winning line. The best part is comparing notes: we all see a board differently, so sharing how you got there helps everyone learn.

<b>How to join in</b>
1. Try the puzzle on your own first.
2. Reply to the puzzle post with your line, step by step, and why you chose it.
3. Hide your answer with Telegram's Spoiler formatting, so others can still try.
4. Stuck, or found a different line? Share that too. Wrong turns are useful for everyone.

Have fun! 🎉"""


def render(e):
    x = {k: html.escape(str(e.get(k, "")), quote=False) for k in ("title", "difficulty", "matchup", "goal", "about")}
    return (f"<b>🧩 New puzzle: {x['title']}</b>\n\n{x['about']}\n\n"
            f"⚔️ Matchup: <b>{x['matchup']}</b>\n🎯 Goal: <b>{x['goal']}</b>\n🔥 Difficulty: <b>{x['difficulty']}</b>\n\n"
            f"▶️ <a href=\"{html.escape(e['link'])}\">Play it on perfection.gg</a>\n\n"
            "💬 <b>How did you solve it?</b> Reply with your line and your thinking, so we can all learn from each other. Please hide answers with Spoiler formatting.")


POLL = ["✅ Solved it", "🧩 Still trying", "🆘 Need help or a hint"]


def pin(msg):
    r = requests.post(f"https://api.telegram.org/bot{m.TOKEN}/pinChatMessage", timeout=60,
                      json={"chat_id": m.CHAT_ID, "message_id": msg, "disable_notification": True}).json()
    print("pinned", r.get("ok"), msg, r.get("description", ""))


def can_pin():
    """Prints whether the bot may pin here; sends nothing."""
    api = f"https://api.telegram.org/bot{m.TOKEN}/"
    me = requests.get(api + "getMe", timeout=30).json().get("result", {})
    r = requests.get(api + "getChatMember", params={"chat_id": m.CHAT_ID, "user_id": me.get("id")}, timeout=30).json()
    got = r.get("result") or {}
    print("bot", me.get("username"), "status", got.get("status"), "can pin", got.get("can_pin_messages"), r.get("description", ""))


def poll(id_, e, msg, posted):
    """One poll per puzzle, replying to its post; saved first so it can never be sent twice."""
    posted.setdefault("_polls", []).append(id_)
    m.save(posted, "Puzzle poll sent")
    r = requests.post(f"https://api.telegram.org/bot{m.TOKEN}/sendPoll", timeout=60, json={
        "chat_id": m.CHAT_ID, "message_thread_id": int(m.THREAD_ID), "reply_parameters": {"message_id": msg},
        "question": f"{e['title']}: how did you do?"[:300], "options": [{"text": o} for o in POLL], "is_anonymous": False}).json()
    num = (r.get("result") or {}).get("message_id")
    print("poll sent", r.get("ok"), num, r.get("description", ""))
    return num


def main():
    if m.DRY and m.TOKEN:
        can_pin()
    queue, posted = m.load(Path("state/puzzles_queue.json")), m.load(m.POSTED)
    todo = []
    for id_, e in queue.items():
        pic = Path("state/puzzle_img") / Path(e.get("image") or "none").name
        if id_ in posted:
            continue
        if not all(e.get(k) for k in ("title", "difficulty", "matchup", "goal", "about")) or not str(e.get("link", "")).startswith("https://") or not pic.is_file():
            print("rejected", id_)
            continue
        todo.append((id_, e, pic))
    sent = posted.setdefault("_messages", {})
    late = [(i, queue[i], n) for i, n in sent.items() if i in queue and i not in posted.get("_polls", [])]
    print(f"{len(todo)} to post, {len(late)} posted earlier without a poll")
    if not todo and not late:
        return
    if not m.DRY:
        who = requests.get(f"https://api.telegram.org/bot{m.TOKEN}/getMe", timeout=30).json().get("result", {}).get("username", "")
        if who.lower() != BOT.lower():
            sys.exit(f"token belongs to @{who}, not @{BOT}; nothing sent")
        print("posting as", who)
    now = dt.datetime.now(m.SGT).date().isoformat()
    if "_intro" not in posted:
        if m.DRY:
            print(INTRO)
        else:
            posted["_intro"] = now
            m.save(posted, "Puzzle introduction sent")
            m.send(INTRO)
    for id_, e, pic in todo[:5]:
        if m.DRY:
            print("--- DRY", id_, pic, m.seen_len(render(e)), render(e), sep="\n")
            continue
        posted[id_] = now
        m.save(posted, "Puzzle post sent")
        r = requests.post(f"https://api.telegram.org/bot{m.TOKEN}/sendPhoto", timeout=120, files={"photo": ("p.jpg", pic.read_bytes())},
                          data={"chat_id": m.CHAT_ID, "message_thread_id": m.THREAD_ID, "caption": render(e), "parse_mode": "HTML"}).json()
        msg = (r.get("result") or {}).get("message_id")
        print("puzzle sent", r.get("ok"), msg, r.get("description", ""))
        if msg:
            sent[id_] = msg
            num = poll(id_, e, msg, posted)
            if num:
                pin(num)
            pin(msg)  # last, so the puzzle shows first in the pinned bar
    for id_, e, msg in late:
        print("--- DRY poll for", id_, POLL) if m.DRY else poll(id_, e, msg, posted)


if __name__ == "__main__":
    main()
