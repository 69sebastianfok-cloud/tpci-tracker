"""Read-only probe of merch sources. Prints samples only."""
import re, json, os, requests
UA={"User-Agent":"Mozilla/5.0 (compatible; tpci-tracker merch alerts)"}
for h in ["pokecamatomeru","pokemoncenterPR","PokemonCenterOnl","pokemon_cojp"]:
    try:
        r=requests.get(f"https://syndication.twitter.com/srv/timeline-profile/screen-name/{h}",headers=UA,timeout=30)
        m=re.search(r'<script id="__NEXT_DATA__"[^>]*>([\s\S]*?)</script>',r.text)
        es=json.loads(m.group(1))["props"]["pageProps"].get("timeline",{}).get("entries",[]) if m else []
        print("==X",h,r.status_code,len(es))
        ds=[]
        for e in es:
            t=e.get("content",{}).get("tweet",{}); ds.append(t.get("created_at"))
        print("dates",ds[:6],"...",sorted(ds,key=lambda d:d or "")[-2:])
        for e in es[:4]:
            t=e["content"]["tweet"]; print(json.dumps({k:t.get(k) for k in("id_str","created_at","full_text")},ensure_ascii=False)[:900]); print("urls",[u.get("expanded_url") for u in t.get("entities",{}).get("urls",[])])
    except Exception as x: print("==XERR",h,str(x)[:200])
for u in ["https://www.pokemon.co.jp/goods/","https://asia-press.portal-pokemon.com/","https://www.pokemon-card.com/info/"]:
    r=requests.get(u,headers=UA,timeout=30); r.encoding="utf-8"
    print("==",u,r.status_code); print("scripts",re.findall(r'<script[^>]+src="([^"]+)"',r.text)[:25]); print("json",re.findall(r'[\w/.\-:]+\.json[^"\' ]*',r.text)[:10])
    if "goods" not in u: print(re.findall(r'<a[^>]+href="([^"]+)"[^>]*>\s*(?:<[^>]+>\s*)*([^<]{8,90})',r.text)[:25])
try:
    r=requests.post("https://models.github.ai/inference/chat/completions",headers={"Authorization":"Bearer "+os.environ["GITHUB_TOKEN"]},json={"model":"openai/gpt-4.1-mini","messages":[{"role":"user","content":"Translate to English: 店頭で応募受付 ※ゴールドスマイル会員以上が対象"}]},timeout=60); print("==MODELS",r.status_code,r.text[:300])
except Exception as x: print("==MODELS ERR",x)
