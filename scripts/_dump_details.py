import re,requests
for tid in ["6b1e3999d3a8bbad63668a9b","6b2d08be5f0cd3586df62d00"]:
    h=requests.get(f"https://play.limitlesstcg.com/tournament/{tid}/details",headers={"User-Agent":"Mozilla/5.0"},timeout=60).text
    i=h.find('<div class="infobox')
    if i<0: i=h.find('infobox')
    seg=h[i:i+4000] if i>=0 else h[:4000]
    print("=====",tid, "infobox at", i)
    print(re.sub(r'\s+',' ',re.sub(r'<(script|style).*?</\1>','',seg,flags=re.S)))
    t=re.sub(r'<[^>]+>',' ',h); t=re.sub(r'\s+',' ',t)
    for kw in ["Best of","Registration","registration clos","Phase","Swiss","rounds","Bo3","BO3","data-time"]:
        for m in list(re.finditer(kw,t))[:3]: print(kw,"::",t[max(0,m.start()-120):m.start()+160])
    print("data-time attrs:", re.findall(r'data-time="(\d+)"',h)[:5])
