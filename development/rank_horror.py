"""Rank the Horror Hub preview. Sources are evidence, not measured fan scores."""
import argparse, datetime as dt, gzip, json, math, random, collections
from pathlib import Path
from scan_horror import normalize, matches, api, detail
ROWS=[
("new-trending","New & Trending"),("daily-shuffle","Daily Shuffle"),("must-watch","Must Watch"),
("horror-series","Horror Series"),("pre-1970","Pre-1970"),("1970-1994","1970–1994"),
("1995-2009","1995–2009"),("2010-present","2010–Present"),("b-horror","B Horror"),
("franchises","Franchises"),("slasher","Slasher"),("supernatural","Supernatural"),
("found-footage","Found Footage"),("monsters","Monsters & Creatures"),("gore","Gore / Torture"),
("sci-fi-horror","Sci-Fi Horror"),("zombies","Zombies"),("thriller-mystery","Thriller & Mystery"),
("comedy-horror","Comedy Horror"),("psychological","Psychological Horror"),("family-halloween","Family Halloween")]
TERMS={
"slasher":"slasher|masked killer|serial killer|killer clown|murder spree|stalk and slash",
"supernatural":"supernatural horror|ghost|haunted house|haunting|demonic possession|demon|exorcism|evil spirit|paranormal|witchcraft|curse|possessed",
"found-footage":"found footage|mockumentary|screenlife|handheld camera|documentary footage",
"monsters":"monster|creature feature|killer animal|giant monster|shark|werewolf|vampire|giant spider|mutant creature|sea monster|creature|giant insect",
"gore":"gore|splatter|body horror|torture|torture porn|graphic violence|extreme horror|cannibalism|gory",
"zombies":"zombie|zombies|undead|zombie apocalypse|living dead|infected|rage virus",
"psychological":"psychological horror|psychological thriller|paranoia|hallucination|psychosis|unreliable narrator|mental breakdown|psychological terror|gaslighting|descent into madness",
"family-halloween":"halloween|witch|ghost|monster|haunted house|vampire|werewolf|spooky|trick or treat|frankenstein"}
CAMP="b movie|camp|campy|camp classic|cult film|cult classic|low budget|exploitation|grindhouse|cheesy|schlock|splatter|monster movie|creature feature|killer animal|giant monster|killer clown|shark|mutant creature"
def norm(s):return normalize(s).strip()
def yr(x):
    try:return int(x.get("date","")[:4])
    except (TypeError,ValueError):return 0
def match_terms(x,terms):
    kw=[normalize(k) for k in x.get("keywords",[])];t=normalize(x["title"]);o=normalize(x.get("overview",""))
    points=0;hits=[]
    for phrase in terms.split("|"):
        n=(5 if any(matches(phrase,k) for k in kw) else 0)+(3 if matches(phrase,t) else 0)+(1 if matches(phrase,o) else 0)
        if n:points+=n;hits.append(phrase)
    return points,hits
def confidence(x):
    n=x.get("vote_count",0);v=x.get("vote_average",0)
    return (n*v+30*5.8)/(n+30)/10
def recognition(x):
    return min(1,math.log10(x.get("vote_count",0)+1)/4)
def source_counts(x):
    e=x.get("evidence",[])
    general=set(f.split("#")[0] for f in e if f.startswith(("fan-poll:","general:")))
    fan=set(f for f in e if f.startswith(("b-fan:","b:")))
    editorial=set(f for f in e if f.startswith("b-editorial:"))
    return len(general),len(fan),len(editorial),("editorial-b-example" in e)
def cult_signal(x):
    # Age + evidence of continuing interest, not notoriety itself.
    age=max(0,dt.date.today().year-yr(x))
    c,h=match_terms(x,"cult film|cult classic|camp classic|midnight movie|grindhouse")
    g,b,e,m=source_counts(x)
    return min(1,.28+(.25 if c>=5 else 0)+min(.2,age/125)+.15*recognition(x)+min(.22,.08*(g+b+e)))
def fan_signal(x,bmode=False):
    g,b,e,m=source_counts(x)
    # Unknown is a neutral prior, not zero or an invented community rating.
    if bmode:
        return min(1,.42+.20*min(b,2)+.13*min(e,2)+(.07 if m else 0))
    return min(1,.46+.20*min(g,2)+.10*min(b+e,2))
def score(x,fit=1,bmode=False):
    c=confidence(x);r=recognition(x);l=cult_signal(x)
    if bmode:
        return .40*fan_signal(x,True)+.30*fit+.15*c+.10*l+.05*r
    return .30*fan_signal(x)+.25*fit+.20*c+.15*l+.10*r
def classify(x):
    g=set(x.get("genres",[]));n=x.get("vote_count",0);v=x.get("vote_average",0);y=yr(x);f=x.get("evidence",[])
    general,b,editorial,manual=source_counts(x)
    fit={};why={};t=norm(x["title"])
    if not x.get("poster") or not x.get("overview") or y<1900 or y>dt.date.today().year:return fit,why
    family=10751 in g and match_terms(x,TERMS["family-halloween"])[0]>=4
    # TMDB TV has no standard horror genre. Demand specific horror evidence.
    tvstrong=match_terms(x,"horror|supernatural horror|ghost|haunted house|demonic possession|zombie|vampire|werewolf|slasher|monster|serial killer|paranormal")[0]
    if x["type"]=="series":
        if n>=10 and v>=5.5 and tvstrong>=5 and g.intersection({18,9648,10765,80}):
            fit["horror-series"]=min(1,.45+tvstrong*.045)
        return fit,why
    horror=27 in g or general>0 or b>0 or editorial>0 or manual
    if family and n>=10 and v>=4.8:
        fit["family-halloween"]=min(1,.5+match_terms(x,TERMS["family-halloween"])[0]*.05)
    if not horror:return fit,why
    # General categories have higher quality standards than B Horror.
    good=(n>=20 and v>=5.1) or (n>=10 and v>=5.8) or (general>0 and n>=5 and v>=4.5)
    if good:
        era="pre-1970" if y<1970 else "1970-1994" if y<1995 else "1995-2009" if y<2010 else "2010-present"
        fit[era]=1
        for key,terms in TERMS.items():
            if key=="family-halloween":continue
            p,h=match_terms(x,terms)
            if p>=4:
                fit[key]=min(1,.50+p*.045);why[key]=h
        if 878 in g:fit["sci-fi-horror"]=.95
        if 35 in g:fit["comedy-horror"]=.95
        if 53 in g or 9648 in g:fit["thriller-mystery"]=.88
        if x.get("collection"):fit["franchises"]=.95
    cp,h=match_terms(x,CAMP)
    low=x.get("budget") or 0
    # A budget is supporting evidence only; zero means unknown.
    niche=(cp>=5 and (v<=6.6 or cp>=10)) or b>0 or editorial>0 or manual
    approved_low=(b>=2 or (b>0 and editorial>0) or manual)
    if niche and ((v>=3 and n>=10) or (approved_low and n>=5)):
        if b+editorial+int(manual)>0 or cp>=7 or (cp>=5 and n>=25 and 4<=v<=6.4):
            cf=min(1,.43+min(.38,cp*.035)+(.22 if b or editorial or manual else 0)+(.04 if 0<low<3000000 else 0))
            # Low-budget but conventional franchise/award horror is not the target.
            if general and not b and not manual and cp<10:cf-=.17
            if v<4 and not (b or editorial or manual) and cp<12:pass
            else:fit["b-horror"]=max(.2,cf);why["b-horror"]=h
    return fit,why
def enrich(data):
    sources=json.loads(Path(__file__).with_name("supplemental_fan_sources.json").read_text())
    index=collections.defaultdict(list)
    for x in data:
        if x["type"]=="movie":
            for t in {norm(x["title"]),norm(x.get("original_title") or x["title"])}:index[t].append(x)
    unresolved=[]
    for src in sources:
        for title,year in src["titles"]:
            a=[x for x in index[norm(title)] if abs(yr(x)-year)<=1]
            if len(a)!=1:
                # Explicitly resolve missing seed via TMDB and match title/year.
                result=api("search/movie",query=title) or {}
                candidates=[x for x in result.get("results",[]) if norm(x.get("title",""))==norm(title) and str(x.get("release_date",""))[:4].isdigit() and abs(int(x["release_date"][:4])-year)<=1]
                if len(candidates)==1:
                    z=detail("movie",candidates[0],[])
                    if z:
                        existing=next((x for x in data if x["id"]==z["id"]),None)
                        if existing:a=[existing]
                        else:data.append(z);index[norm(z["title"])].append(z);a=[z]
            if len(a)!=1:unresolved.append([title,year,src["url"]]);continue
            flag=src["kind"]+":"+src["url"]
            if flag not in a[0]["evidence"]:a[0]["evidence"].append(flag)
    return unresolved
def main():
    p=argparse.ArgumentParser();p.add_argument("--source",required=True);p.add_argument("--out",default="refined");a=p.parse_args()
    with gzip.open(a.source,"rt",encoding="utf-8") as f:data=json.load(f)
    unresolved=enrich(data)
    data={x["id"]:x for x in data};data=list(data.values())
    for x in data:x["fits"],x["fit_evidence"]=classify(x)
    pools={}
    targets={"horror-series":250,"pre-1970":200,"1970-1994":450,"1995-2009":450,"2010-present":650,"b-horror":300,"franchises":450,"slasher":400,"supernatural":400,"found-footage":300,"monsters":350,"gore":250,"sci-fi-horror":300,"zombies":250,"thriller-mystery":400,"comedy-horror":300,"psychological":300,"family-halloween":180}
    for k,_ in ROWS[3:]:
        candidates=[x for x in data if k in x["fits"]]
        pools[k]=sorted(candidates,key=lambda x:(-score(x,x["fits"][k],k=="b-horror"),x["id"]))[:targets[k]]
    # Franchise row grouped by recognizable collection; entries ordered chronologically.
    groups=collections.defaultdict(list)
    for x in pools["franchises"]:groups[x["collection"]["id"]].append(x)
    pools["franchises"]=[x for group in sorted(groups.values(),key=lambda a:-max(score(x,.95) for x in a)) if len(group)>=2 for x in sorted(group,key=lambda z:(yr(z),z["id"]))]
    eligible={x["id"]:x for k,row in pools.items() if k not in {"franchises","family-halloween"} for x in row[:max(1,math.ceil(len(row)*.22))]}
    rng=random.Random(str(dt.date.today()))
    buckets=[row[:max(1,math.ceil(len(row)*.22))] for k,row in pools.items() if k not in {"franchises","family-halloween"} and row]
    for b in buckets:rng.shuffle(b)
    rng.shuffle(buckets)
    daily=[];seen=set()
    while len(daily)<200 and any(buckets):
        for b in buckets:
            while b and b[0]["id"] in seen:b.pop(0)
            if b and len(daily)<200:
                x=b.pop(0);daily.append(x);seen.add(x["id"])
    # Must Watch is general quality, not every subgenre's permissive admission rule.
    mustpool=[x for x in data if x["type"]=="movie" and any(k in x["fits"] for k in ("pre-1970","1970-1994","1995-2009","2010-present")) and x["vote_count"]>=40 and x["vote_average"]>=6]
    mustpool.sort(key=lambda x:(-score(x,1),x["id"]))
    week=random.Random(str(dt.date.today().isocalendar()[:2]))
    head=mustpool[:50];tail=mustpool[50:400];week.shuffle(tail);must=(head+tail)[:200]
    def recent(x):
        if not x["fits"] and not (27 in x.get("genres",[]) and x["type"]=="movie"):return None
        if not x.get("poster") or not x.get("overview"):return None
        dates=[x.get("date")]
        if x["type"]=="series" and "horror-series" in x["fits"]:dates.append(x.get("last_air_date"))
        ages=[]
        for d in dates:
            try:ages.append((dt.date.today()-dt.date.fromisoformat(d)).days)
            except (ValueError,TypeError):pass
        age=min([d for d in ages if d>=0],default=999)
        if age>84 or (x["vote_count"]>=5 and x["vote_average"]<4.5):return None
        return (4 if age<=14 else 2.5 if age<=28 else 1 if age<=56 else .1)+score(x)*2+.25*math.log10(x["popularity"]+1)
    new=[(recent(x),x) for x in data];new=[x for _,x in sorted(((s,x) for s,x in new if s is not None),key=lambda a:(-a[0],a[1]["id"]))[:70]]
    rows={"new-trending":new,"daily-shuffle":daily,"must-watch":must,**pools}
    assert list(rows)==[k for k,_ in ROWS] and all(rows.values())
    assert len(daily)==len(must)==200
    assert all(len(r)==len({x["id"] for x in r}) for r in rows.values())
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    with gzip.open(out/"horror-master.json.gz","wt",encoding="utf-8") as f:json.dump(data,f,ensure_ascii=False,separators=(",",":"))
    (out/"catalogs.json").write_text(json.dumps({k:[x["id"] for x in r] for k,r in rows.items()}))
    preview={k:[{"id":x["id"],"title":x["title"],"year":yr(x),"rating":x["vote_average"],"votes":x["vote_count"],"score":round(score(x,x["fits"].get(k,1),k=="b-horror"),4),"fit_evidence":x["fit_evidence"].get(k,[]),"fan_sources":[f for f in x["evidence"] if f.startswith(("fan-poll:","b-fan:","general:","b:","b-editorial:","editorial-"))]} for x in row[:50]] for k,row in rows.items()}
    (out/"top50-review.json").write_text(json.dumps(preview,ensure_ascii=False,indent=2))
    audit={"master":len(data),"unique_visible":len({x["id"] for r in rows.values() for x in r}),"counts":{k:len(r) for k,r in rows.items()},"b_fan_or_editorial":sum(sum(source_counts(x)[1:3])>0 for x in pools["b-horror"]),"b_top50_fan_or_editorial":sum(sum(source_counts(x)[1:3])>0 for x in pools["b-horror"][:50]),"unresolved_supplemental":unresolved,"general_source_titles":sum(source_counts(x)[0]>0 for x in data)}
    (out/"audit.json").write_text(json.dumps(audit,indent=2))
    print(json.dumps(audit,indent=2))
    for k,row in rows.items():print(k,":"," | ".join(f"{x['title']} ({x['vote_average']:.1f})" for x in row[:15]))
if __name__=="__main__":main()
