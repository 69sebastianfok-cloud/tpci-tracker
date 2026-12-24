"""One-off intro message for the online tournament alerts topic (63411)."""
import os
import requests

TEXT = """📣 <b>ONLINE TOURNAMENT ALERTS — NOW LIVE</b>

This topic now lists <b>Limitless online Pokémon TCG tournaments</b> that start in the evening, <b>7pm–12am Singapore time</b>, on weekdays and weekends. A good way to find a challenge to play tonight!

<b>What gets posted</b>
🆕 <b>New tournament</b>, up to 7 days ahead, with:
   • start time and estimated end time (Singapore time)
   • players registered
   • prizes
   • format, BO1 or BO3, and the round structure
   • registration status and the link to join
⏳ <b>Registration closing soon</b>: a reply to that post about 1 hour before start, when check-in opens
🔴 <b>Registration closed</b>: a reply to that post once registration closes

<b>How often</b>
🔄 Checked every 15 minutes, so new tournaments show up within about 15 minutes of being listed on Limitless.

<i>End times are estimates based on current registrations. Prizes are as listed by the organiser.</i>

Good luck and have fun! 🎉"""

r = requests.post(f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage", timeout=60, data={
    "chat_id": "-1002721945854", "message_thread_id": "63411", "text": TEXT,
    "parse_mode": "HTML", "disable_web_page_preview": "true"})
print(r.status_code, r.json().get("ok"), r.json().get("result", {}).get("message_id"), r.json().get("description", ""))
