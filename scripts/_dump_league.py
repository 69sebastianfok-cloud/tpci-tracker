"""Temporary: deck registration details on SG league pages. Prints only."""
import re, html, requests
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
for eid in ["9609", "9597", "9607"]:
    raw = requests.get(f"https://asia.pokemon-card.com/sg/event-search/{eid}/", headers=UA, timeout=60).text
    raw2 = re.sub(r"<(script|style).*?</\1>", " ", raw, flags=re.S)
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw2)))
    print("=====", eid)
    for m in re.finditer(r"deck", text, re.I):
        print("   ::", text[max(0, m.start()-200):m.start()+250])
    for m in re.finditer(r'class="[^"]*(deck|Deck)[^"]*"', raw):
        print("   CLASS:", re.sub(r"\s+", " ", raw[m.start():m.start()+400]))
for path in ["/sg/info/"]:
    raw = requests.get("https://asia.pokemon-card.com" + path, headers=UA, timeout=60).text
    for m in re.finditer(r'<a[^>]+href="([^"]+)"[^>]*class="info-column-item[^"]*"[^>]*>(.*?)</a>', raw, re.S):
        t = html.unescape(re.sub(r"<[^>]+>|\s+", " ", m.group(2))).strip()
        if re.search(r"deck", t, re.I):
            print("NEWS:", t[:160], m.group(1))
