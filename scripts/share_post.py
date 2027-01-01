"""One-off decklists that Sebastian asks to share in the Japan decklist topic (51634), as @JapanTCG_Bot.

state/share_queue.json: {id: {"image": file in state/share_img/, "caption": plain text, max 1024}}. Each goes out once.
Writes only state/share_posted.json, saved before the send. DRY_RUN=1 prints only.
"""
import datetime as dt
import os
import sys
from pathlib import Path

import requests

os.environ["THREAD_ID"] = "51634"
import merch_post as m  # noqa: E402

m.POSTED = Path("state/share_posted.json")
queue, posted = m.load(Path("state/share_queue.json")), m.load(m.POSTED)
todo = [(i, e) for i, e in queue.items() if i not in posted]
print(len(todo), "to post")
if todo and not m.DRY:
    who = requests.get(f"https://api.telegram.org/bot{m.TOKEN}/getMe", timeout=30).json().get("result", {}).get("username", "")
    if who.lower() != "japantcg_bot":
        sys.exit(f"token belongs to @{who}; nothing sent")
for i, e in todo:
    pic = (Path("state/share_img") / Path(e["image"]).name).read_bytes()
    if m.DRY:
        print(len(e["caption"]), e["caption"], sep="\n")
        continue
    posted[i] = dt.datetime.now(m.SGT).date().isoformat()
    m.save(posted, "Shared decklist sent")
    r = requests.post(f"https://api.telegram.org/bot{m.TOKEN}/sendPhoto", timeout=120, files={"photo": ("deck.jpg", pic)},
                      data={"chat_id": m.CHAT_ID, "message_thread_id": m.THREAD_ID, "caption": e["caption"]}).json()
    print("share sent", r.get("ok"), (r.get("result") or {}).get("message_id"), r.get("description", ""))
