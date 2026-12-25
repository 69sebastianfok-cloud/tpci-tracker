"""Temporary: what official links do the card-show source pages carry? Prints only."""
import json, re, html
import requests
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
AGG = re.compile(r"zayntcg|tcgtalk|sgcardshow|google\.|gstatic|schema\.org|wp-content|fonts|cloudflare|jsdelivr|facebook\.com/sharer|twitter\.com/intent|wa\.me", re.I)
for url in ["https://tcgtalk.com/guides/singapore-pokemon-tradeshows-2026", "https://sgcardshow.com/", "https://www.zayntcg.com/trade-shows"]:
    raw = requests.get(url, headers=UA, timeout=60).text
    print("=====", url, len(raw))
    n = 0
    for blob in re.findall(r"<script[^>]*application/ld\+json[^>]*>([\s\S]*?)</script>", raw, re.I):
        try:
            j = json.loads(blob)
        except Exception:
            continue
        def walk(o):
            global n
            if isinstance(o, dict):
                t = o.get("@type"); t = t if isinstance(t, list) else [t]
                if any(isinstance(x, str) and x.endswith("Event") for x in t) and n < 4:
                    n += 1
                    print("LD EVENT keys:", sorted(o.keys()))
                    print("   ", json.dumps({k: o.get(k) for k in ("name", "url", "sameAs", "organizer", "offers", "mainEntityOfPage")}, ensure_ascii=False)[:600])
                for v in o.values(): walk(v)
            elif isinstance(o, list):
                for v in o: walk(v)
        walk(j)
    links = re.findall(r'<a[^>]+href="(https?://[^"]+)"[^>]*>(.*?)</a>', raw, re.S)
    ext = [(h, html.unescape(re.sub(r"<[^>]+>", "", t)).strip()[:50]) for h, t in links if not AGG.search(h)]
    print(f"external links: {len(ext)}")
    for h, t in ext[:60]:
        print("   ", t, "->", h[:120])
    # show raw html around first show name to see per-row links
    i = raw.find("Award X")
    print("AROUND 'Award X':", re.sub(r"\s+", " ", raw[max(0, i-1500):i+1500])[:3000])
