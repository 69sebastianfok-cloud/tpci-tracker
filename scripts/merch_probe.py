"""Read-only probe: which merch sources can GitHub's runners reach? Prints status and a short sample only."""
import re, requests
UA={"User-Agent":"Mozilla/5.0 (compatible; tpci-tracker merch alerts)"}
for u in ["https://www.pokemoncenter-online.com/robots.txt","https://www.pokemoncenter-online.com/",
 "https://www.pokemoncenter-online.com/news/","https://www.pokemoncenter-online.com/new/","https://www.pokemoncenter-online.com/lottery/apply.html",
 "https://syndication.twitter.com/srv/timeline-profile/screen-name/pokecamatomeru","https://pokecamatomeru.com/",
 "https://www.pokemon-card.com/info/","https://www.pokemon.co.jp/goods/","https://voice.pokemon.co.jp/",
 "https://open.er-api.com/v6/latest/JPY"]:
    try:
        r=requests.get(u,headers=UA,timeout=30)
        r.encoding=r.apparent_encoding if "html" in r.headers.get("content-type","") else r.encoding
        t=re.sub(r"\s+"," ",re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>|<[^>]+>"," ",r.text)) if "html" in r.headers.get("content-type","") else r.text
        print("==",r.status_code,r.url,len(r.text),"\n",t[:900])
    except Exception as e: print("==ERR",u,str(e)[:200])
