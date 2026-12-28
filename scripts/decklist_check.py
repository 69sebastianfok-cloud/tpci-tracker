"""Which bot would post, and is it allowed to? Sends nothing."""
import os
import requests
for k in sorted(os.environ):
    if k.startswith("TRY_"):
        print("CHECK", k[4:], "exists" if os.environ[k] else "missing")
tok = os.environ.get("JAPAN_BOT_TOKEN", "")
print("CHECK JAPAN_BOT_TOKEN present:", bool(tok))
if tok:
    def call(m, **p):
        try:
            return requests.post(f"https://api.telegram.org/bot{tok}/{m}", data=p, timeout=30).json()
        except requests.RequestException as e:
            return {"ok": False, "description": type(e).__name__}
    me = call("getMe")
    print("CHECK bot:", me.get("ok"), (me.get("result") or {}).get("username"), me.get("description", ""))
    m = call("getChatMember", chat_id="-1002721945854", user_id=(me.get("result") or {}).get("id"))
    print("CHECK in group:", m.get("ok"), (m.get("result") or {}).get("status"), m.get("description", ""))
