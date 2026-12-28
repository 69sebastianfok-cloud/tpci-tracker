"""Read-only checks: can GitHub read Pokekameshi, and can the bots reach the topic? Sends no messages."""
import os
import re
import requests

CHAT, THREAD = "-1002721945854", "51634"
UA = {"User-Agent": "tpci-tracker/1.0 (+https://github.com/69sebastianfok-cloud/tpci-tracker)"}

for u in ("https://pokekameshi.com/robots.txt", "https://pokekameshi.com/cityleague20261227/",
          "https://pokekameshi.com/cityleague20261227/2/", "https://pokekameshi.com/cityleague20261228/",
          "https://www.pokemon-card.com/deck/deckView.php/deckID/FVkdkF-ky1tUS-k5bVdk.png"):
    try:
        r = requests.get(u, headers=UA, timeout=40)
        t = r.text if "image" not in r.headers.get("content-type", "") else ""
        print("FETCH", u, r.status_code, r.headers.get("content-type"), r.headers.get("server"), len(r.content),
              "winners:", len(re.findall("優勝：", t)))
        if u.endswith("robots.txt") or r.status_code >= 400:
            print(t[:700])
    except Exception as e:
        print("FETCH", u, "ERROR", type(e).__name__)


def call(tok, method, **p):
    try:
        return requests.post(f"https://api.telegram.org/bot{tok}/{method}", data=p, timeout=30).json()
    except Exception as e:  # never print the exception text: it contains the token
        return {"ok": False, "description": type(e).__name__}


for name in ("TPCI_BOT_TOKEN", "LEAGUE_BOT_TOKEN"):
    tok = os.environ.get(name, "")
    if not tok:
        print("BOT", name, "secret is empty")
        continue
    me = call(tok, "getMe")
    print("BOT", name, me.get("ok"), (me.get("result") or {}).get("username"), me.get("description", ""))
    uid = (me.get("result") or {}).get("id")
    m = call(tok, "getChatMember", chat_id=CHAT, user_id=uid)
    res = m.get("result") or {}
    print("  member:", m.get("ok"), m.get("description", ""), {k: v for k, v in res.items() if k != "user"})
    c = call(tok, "getChat", chat_id=CHAT)
    res = c.get("result") or {}
    print("  chat:", c.get("ok"), c.get("description", ""), res.get("is_forum"), res.get("permissions"))
    for th in (THREAD, "999999999"):
        a = call(tok, "sendChatAction", chat_id=CHAT, message_thread_id=th, action="typing")
        print("  topic", th, a.get("ok"), a.get("description", ""))
