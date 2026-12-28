"""Welcomes new members of the MP Pokemon / Team Nakayoshi group (admin bot, ADMIN_BOT_TOKEN).

Polls getUpdates (no webhook) every few minutes. For everyone who joined since the last run:
  topic 25679: a welcome asking them to read and follow the group rules
  topic 17581: a request to introduce themselves in the group's format
Joins in one run are greeted together. The update offset is kept in state/welcome.json.
The first run only records the offset (nobody who joined before setup is greeted).
DRY_RUN=1 prints only.
"""
import html
import json
import os
import sys
from pathlib import Path

import requests

TOKEN = os.environ.get("ADMIN_BOT_TOKEN", "")
CHAT_ID = int(os.environ.get("CHAT_ID", "-1002721945854"))
RULES_THREAD = os.environ.get("RULES_THREAD", "25679")
INTRO_THREAD = os.environ.get("INTRO_THREAD", "17581")
DRY = os.environ.get("DRY_RUN", "1") != "0"
STATE = Path("state/welcome.json")
API = f"https://api.telegram.org/bot{TOKEN}"


def mention(u):
    name = " ".join(x for x in (u.get("first_name"), u.get("last_name")) if x) or u.get("username") or "there"
    return f'<a href="tg://user?id={u["id"]}">{html.escape(name)}</a>'


def send(thread, text):
    if DRY:
        print(f"--- DRY to topic {thread}\n{text}\n")
        return
    r = requests.post(f"{API}/sendMessage", data={"chat_id": CHAT_ID, "message_thread_id": thread, "text": text,
                                                  "parse_mode": "HTML", "disable_web_page_preview": "true"}, timeout=60).json()
    print("sent", thread, r.get("ok"), r.get("result", {}).get("message_id"), r.get("description", ""))
    if not r.get("ok"):
        raise SystemExit(1)


def main():
    if not TOKEN:
        print("ADMIN_BOT_TOKEN is not set yet; nothing to do")
        return
    st = json.loads(STATE.read_text()) if STATE.exists() else {}
    first_run = "offset" not in st
    params = {"timeout": 0, "allowed_updates": json.dumps(["message", "chat_member"])}
    if not first_run:
        params["offset"] = st["offset"]
    ups = requests.get(f"{API}/getUpdates", params=params, timeout=60).json()
    if ups.get("error_code") == 409:
        print("webhook is active: the Cloudflare worker handles welcomes now")
        return
    if not ups.get("ok"):
        sys.exit(f"getUpdates failed: {ups.get('description')}")
    joined, seen = [], set(st.get("recent", []))
    last = st.get("offset", 0) - 1
    for u in ups["result"]:
        last = max(last, u["update_id"])
        users = []
        m = u.get("message") or {}
        if m.get("chat", {}).get("id") == CHAT_ID and m.get("new_chat_members"):
            users += m["new_chat_members"]
        cm = u.get("chat_member") or {}
        if cm.get("chat", {}).get("id") == CHAT_ID:
            old, new = cm.get("old_chat_member", {}).get("status"), cm.get("new_chat_member", {}).get("status")
            if old in ("left", "kicked") and new in ("member", "restricted"):
                users.append(cm["new_chat_member"]["user"])
        for usr in users:
            if usr.get("is_bot") or usr["id"] in seen:
                continue
            seen.add(usr["id"])
            joined.append(usr)
    st["offset"] = last + 1
    st["recent"] = list(seen)[-300:]
    print(f"{len(ups['result'])} updates, {len(joined)} new members{' (first run: recording only)' if first_run else ''}")
    if joined and not first_run:
        who = ", ".join(mention(u) for u in joined)
        send(RULES_THREAD,
             f"👋 Welcome to <b>MP Pokemon / Team Nakayoshi</b>, {who}!\n\n"
             "Please take a moment to read the group rules in this topic and abide by them, "
             "so the chat stays friendly and fun for everyone. 🙏")
        send(INTRO_THREAD,
             f"✨ Hi {who}! We'd love to get to know you. Please introduce yourself here in this format:\n\n"
             "- Nickname:\n- Age:\n- Favorite Pokemon:\n- Goals in Pokemon TCG:\n- Fun Fact About Yourself:\n"
             "- Collection Focus:\n- How long have you played the TCG:")
    if not DRY:
        STATE.write_text(json.dumps(st, indent=1) + "\n")


if __name__ == "__main__":
    main()
