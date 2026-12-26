"""Temporary: what timing info do SG league event pages carry? Prints only."""
import re, html, requests
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
ids = "9135 8993 9153 9106 9410 9144 9472 9609 9617 9616 9597 9596 9607 9608 9610 9611".split()
for i, eid in enumerate(ids):
    raw = requests.get(f"https://asia.pokemon-card.com/sg/event-search/{eid}/", headers=UA, timeout=60).text
    raw = re.sub(r"<(script|style).*?</\1>", " ", raw, flags=re.S)
    labels = re.findall(r"<th[^>]*>(.*?)</th>\s*<td[^>]*>(.*?)</td>", raw, re.S)
    text = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw)))
    title = html.unescape(re.sub(r"<[^>]+>", "", (re.search(r"<h1[^>]*>(.*?)</h1>", raw, re.S) or [None, "?"])[1])).strip()
    print(f"===== {eid} {title[:80]}")
    for th, td in labels:
        th = re.sub(r"<[^>]+>|\s+", " ", th).strip(); td = html.unescape(re.sub(r"<[^>]+>|\s+", " ", td)).strip()
        print(f"   [{th}] {td[:300]}")
    for m in re.finditer(r"(walk[- ]?in|check[- ]?in|registration desk|start(s|ing)? (at|time)|commence|reporting time|doors open|arrive)", text, re.I):
        print("   ::", text[max(0, m.start()-150):m.start()+200])
    if i == 0:
        j = text.find("Event"); print("   FULL TEXT SAMPLE:", text[:4000])
