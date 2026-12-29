"""Horror Hub candidate scan. No catalog publishing or ranking claims."""
import argparse, concurrent.futures, datetime as dt, gzip, json, math, os, re, time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen
from urllib.error import HTTPError, URLError
TODAY=dt.date.today()
def api(path, **params):
    params["api_key"]=os.environ["TMDB_API_KEY"]
    for i in range(5):
        try:
            with urlopen("https://api.themoviedb.org/3/"+path+"?"+urlencode(params), timeout=30) as r:
                return json.load(r)
        except HTTPError as e:
            if e.code==404: return None
            if e.code not in (429,500,502,503,504): raise RuntimeError(f"TMDB HTTP {e.code} at {path}") from None
            time.sleep(min(30,2**i))
        except (URLError,TimeoutError):
            time.sleep(2**i)
    raise RuntimeError(f"TMDB retries exhausted: {path}")

def normalize(s):
    return " "+re.sub(r"[^a-z0-9]+"," ",str(s).lower()).strip()+" "
def matches(phrase,text):
    return normalize(phrase) in text


def detail(kind,item,flags):
    d=api(f"{kind}/{item['id']}",append_to_response="external_ids,keywords")
    if not d or d.get("adult"):return None
    genres={g["id"] for g in d.get("genres",[])}
    imdb=(d.get("external_ids") or {}).get("imdb_id") or d.get("imdb_id")
    # User-requested feature documentary exception; never admit documentary TV generally.
    if genres.intersection({99,10763,10767,10764}) and not (kind=="movie" and imdb=="tt2637720" and "editorial-must-watch" in flags):return None
    if not imdb or not re.fullmatch(r"tt\d+",imdb):return None
    title=d.get("title") or d.get("name")
    if not title:return None
    keys=d.get("keywords",{})
    date=d.get("release_date") or d.get("first_air_date") or ""
    return dict(id=imdb,tmdb_id=d["id"],type="movie" if kind=="movie" else "series",title=title,original_title=d.get("original_title") or d.get("original_name"),date=date,overview=d.get("overview",""),poster=d.get("poster_path"),language=d.get("original_language"),vote_average=d.get("vote_average",0),vote_count=d.get("vote_count",0),popularity=d.get("popularity",0),keywords=[k["name"] for k in (keys.get("keywords") or keys.get("results") or [])],genres=sorted(genres),budget=d.get("budget"),revenue=d.get("revenue"),collection=d.get("belongs_to_collection"),runtime=d.get("runtime"),last_air_date=d.get("last_air_date"),next_episode=d.get("next_episode_to_air"),episodes=d.get("number_of_episodes"),evidence=flags)

def main():
    p=argparse.ArgumentParser();p.add_argument("--out",default="review");a=p.parse_args()
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    evidence=json.loads(Path(__file__).with_name("fan_seeds.json").read_text())
    candidates={}
    def add(kind,x,flag):
        key=(kind,x["id"])
        if key not in candidates:candidates[key]=[x,[]]
        if flag not in candidates[key][1]:candidates[key][1].append(flag)
    def collect(kind,params,pages,flag):
        for page in range(1,pages+1):
            d=api("discover/"+kind,include_adult="false",page=page,**params)
            if not d:break
            for x in d.get("results",[]):add(kind,x,flag)
            if page>=d.get("total_pages",0):break
    # Broad horror coverage and independent age strata avoid the popularity-only trap.
    collect("movie",{"with_genres":"27","vote_count.gte":20,"vote_average.gte":4.5,"sort_by":"vote_count.desc"},70,"general-horror")
    for start,end in [(1900,1969),(1970,1994),(1995,2009),(2010,2026)]:
        end=min(end,TODAY.year)
        if start>end:continue
        base={"with_genres":"27","primary_release_date.gte":f"{start}-01-01","primary_release_date.lte":f"{end}-12-31"}
        collect("movie",{**base,"vote_count.gte":10,"vote_average.gte":4.5,"sort_by":"vote_average.desc"},15,"era-quality")
        collect("movie",{**base,"vote_count.gte":10,"vote_average.gte":3,"vote_average.lte":6.4,"sort_by":"vote_count.desc"},18,"b-horror-candidate")
    # Targeted keyword discovery: use actual TMDB keyword IDs, not guessed IDs.
    terms=["slasher","serial killer","ghost","haunted house","demonic possession","found footage","monster","creature feature","gore","torture","body horror","zombie","psychological horror","horror comedy","b movie","cult film","camp","low budget","exploitation","killer animal","shark","halloween","vampire","werewolf","survival horror","supernatural horror"]
    keyword_ids={}
    for term in terms:
        d=api("search/keyword",query=term) or {}
        exact=[x for x in d.get("results",[]) if normalize(x.get("name",""))==normalize(term)]
        if not exact:continue
        kid=exact[0]["id"];keyword_ids[term]=kid
        collect("movie",{"with_genres":"27","with_keywords":str(kid),"vote_count.gte":10,"vote_average.gte":3,"sort_by":"vote_count.desc"},8,"keyword:"+term)
        collect("tv",{"with_keywords":str(kid),"vote_count.gte":10,"sort_by":"vote_count.desc"},3,"tv-keyword:"+term)
    collect("movie",{"with_genres":"27","primary_release_date.gte":str(TODAY-dt.timedelta(days=112)),"primary_release_date.lte":str(TODAY),"sort_by":"popularity.desc"},15,"recent")
    for kid in [keyword_ids.get(k) for k in ("halloween","ghost","monster","vampire")]:
        if kid:collect("movie",{"with_genres":"10751","with_keywords":str(kid),"vote_count.gte":10,"sort_by":"vote_count.desc"},4,"family-candidate")
    unresolved=[]
    def resolve(title,year,flag):
        d=api("search/movie",query=title,year=year) or {}
        matches=[x for x in d.get("results",[]) if normalize(x.get("title",""))==normalize(title) or normalize(x.get("original_title",""))==normalize(title)]
        matches=[x for x in matches if str(x.get("release_date",""))[:4]==str(year)]
        if not matches:
            unresolved.append({"title":title,"year":year,"evidence":flag});return
        x=max(matches,key=lambda x:x.get("vote_count",0));add("movie",x,flag)
    for idx,(t,y) in enumerate(evidence["general"]["titles"],1):resolve(t,y,"fan-poll:"+evidence["general"]["source"]+"#rank-"+str(idx))
    for source in evidence["b"]:
        for t,y in source["titles"]:resolve(t,y,"b-fan:"+source["source"])
    for t,y in evidence["editorial"]:resolve(t,y,"editorial-b-example")
    print("Raw candidates:",len(candidates),"keyword IDs:",keyword_ids,"unresolved seeds:",unresolved,flush=True)
    # Cap broad rows, but retain all explicitly sourced seeds and recent candidates.
    ordered=sorted(candidates.items(),key=lambda kv:(-int(any(f.startswith(("fan-poll:","b-fan:","editorial-","recent")) for f in kv[1][1])),-len(kv[1][1]),-kv[1][0].get("vote_count",0),kv[0]))
    selected=ordered[:8500]
    print("Selected for metadata verification:",len(selected),flush=True)
    master={}
    def get(pair):
        (kind,_),(item,flags)=pair
        return detail(kind,item,flags)
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for n,row in enumerate(ex.map(get,selected),1):
            if row:
                if row["id"] in master:
                    row["evidence"]=sorted(set(row["evidence"]+master[row["id"]]["evidence"]))
                master[row["id"]]=row
            if n%500==0:print("Processed",n,"verified",len(master),flush=True)
    data=sorted(master.values(),key=lambda x:x["id"])
    assert len(data)>=1000 and any(x["type"]=="series" for x in data)
    with gzip.open(out/"horror-candidates.json.gz","wt",encoding="utf-8") as f:json.dump(data,f,ensure_ascii=False,separators=(",",":"))
    audit={"raw_candidates":len(candidates),"selected":len(selected),"unique_imdb":len(data),"movies":sum(x["type"]=="movie" for x in data),"series":sum(x["type"]=="series" for x in data),"b_fan_evidence":sum(any(f.startswith("b-fan:") for f in x["evidence"]) for x in data),"general_fan_evidence":sum(any(f.startswith("fan-poll:") for f in x["evidence"]) for x in data),"unresolved_seeds":unresolved,"keyword_ids":keyword_ids}
    (out/"audit.json").write_text(json.dumps(audit,ensure_ascii=False,indent=2))
    print(json.dumps(audit,ensure_ascii=False,indent=2))
if __name__=="__main__":main()
