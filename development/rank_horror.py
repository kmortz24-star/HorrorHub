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
("psychological","Psychological Horror"),("comedy-horror","Comedy Horror"),("family-halloween","Family Halloween")]
TERMS={
"slasher":"slasher|masked killer|killer clown|stalk and slash|slasher killer",
"supernatural":"supernatural horror|ghost|haunted house|haunting|demonic possession|demon|exorcism|evil spirit|paranormal|witchcraft|curse|possessed",
"found-footage":"found footage|mockumentary|screenlife|handheld camera",
"monsters":"monster|creature feature|killer animal|giant monster|shark|werewolf|vampire|giant spider|mutant creature|sea monster|creature|giant insect",
"gore":"gore|splatter|body horror|torture porn|extreme horror|gory|gorefest|dismemberment|cannibalism",
"zombies":"zombie|zombies|zombie apocalypse|living dead|rage virus|zombie infection",
"psychological":"psychological horror|psychological thriller|paranoia|hallucination|psychosis|unreliable narrator|mental breakdown|psychological terror|gaslighting|descent into madness",
"family-halloween":"halloween|witch|ghost|monster|haunted house|vampire|werewolf|spooky|trick or treat|frankenstein"}
CAMP="b movie|campy|camp classic|cult film|cult classic|low budget|exploitation|grindhouse|cheesy|schlock|splatter|monster movie|creature feature|killer animal|giant monster|killer clown|shark|mutant creature"
B_STYLE="b movie|campy|camp classic|cheesy|schlock|grindhouse|direct to video|mockbuster|exploitation"
B_CREATURE="creature feature|killer animal|giant monster|mutant creature|monster movie|shark|giant insect"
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
    general=set(f.split(":",1)[1].split("#")[0].rstrip("/") for f in e if f.startswith(("fan-poll:","general:")))
    fan=set(f.split(":",1)[1].rstrip("/") for f in e if f.startswith(("b-fan:","b:")))
    editorial=set(f.split(":",1)[1].rstrip("/") for f in e if f.startswith("b-editorial:"))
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
        if b_user_favorite(x):return 1.01
        return .40*fan_signal(x,True)+.30*fit+.15*c+.10*l+.05*r
    # Reward a strong rating backed by substantial audience participation.
    # A Bayesian prior reduces the impact of very small voting samples.
    n=x.get("vote_count",0);v=x.get("vote_average",0)
    supported=(n*v+100*5.8)/(n+100)
    quality=max(0,min(1,(supported-4)/5))
    audience=min(1,math.log10(n+1)/4.5)
    return .25*quality+.20*audience+.40*fit+.10*fan_signal(x)+.05*l
def era_score(x):
    n=x.get("vote_count",0);v=x.get("vote_average",0)
    supported=(n*v+100*5.8)/(n+100)
    quality=max(0,min(1,(supported-4)/5))
    audience=min(1,math.log10(n+1)/4.5)
    return .40*quality+.25*audience+.25*fan_signal(x)+.10*cult_signal(x)
# Explicit editorial corrections, not fan-source claims.
# User decisions override database genres in every Horror Hub catalog.
GLOBAL_EXCLUDE={"tt28535715":"Whalefall: survival thriller, not the intended horror viewing mood.","tt0088263":"Michael Jackson's Thriller: music video, not a feature film."}
B_ONLY={"tt0102293":"Riki-Oh: The Story of Ricky: martial arts and splatter cult crossover, not general horror."}
ERAS={"pre-1970","1970-1994","1995-2009","2010-present"}
DAILY_TARGET=250
DAILY_B_TOP=8
DAILY_B_DEEP=5
DAILY_B_TARGET=DAILY_B_TOP+DAILY_B_DEEP
def blocked_horror_title(x):
    names=[norm(x.get("title") or ""),norm(x.get("original_title") or "")]
    return x["id"] in GLOBAL_EXCLUDE or any("demon slayer" in t or "kimetsu no yaiba" in t or t.startswith(("naruto","neon genesis evangelion","the end of evangelion")) or t in {"come and see","ninja scroll"} for t in names)
def family_only(x):
    g=set(x.get("genres",[]))
    return norm(x["title"]).startswith("scooby doo") or x["id"]=="tt1142977" or (x["type"]=="movie" and {16,10751}.issubset(g))
def feature_eligible(x):
    if x["type"]!="movie":return True
    if (x.get("runtime") or 0)<60:return False
    if any(norm(k) in {"music video","short film","concert film"} for k in x.get("keywords",[])):return False
    return True
# Explicit user favorites affect B Horror ranking, not the weekly presentation order.
B_USER_FAVORITES={("thankskilling",2009)}
# B Horror is an editorial style category, not a low-rating category.
B_EXAMPLES={("house of 1000 corpses",2003),("wrong turn 4 bloody beginnings",2011)}
B_MAINSTREAM_PREFIXES=("saw","halloween","the texas chainsaw massacre","the texas chain saw massacre","texas chainsaw","leatherface","friday the 13th","hostel","a nightmare on elm street","the conjuring","insidious","paranormal activity","scream","final destination","the purge","resident evil","child s play","jaws")
B_DENY_TITLES={"terrifier 3","terrifier 2","until dawn","a serbian film","deep blue sea","underwater","the meg","meg 2 the trench","the shallows","shark night 3d","happy death day 2u","death of a unicorn","heart eyes","the dead don t die","godzilla minus zero","godzilla minus one","godzilla","anaconda","the ruins","mimic","under paris","the human centipede first sequence","the human centipede 2 full sequence","the human centipede 3 final sequence","men behind the sun","attack on titan","attack on titan ii end of the world"}
def b_example(x):
    return any(norm(x["title"])==t and abs(yr(x)-y)<=1 for t,y in B_EXAMPLES)
def b_blocked(x):
    t=norm(x["title"])
    # Mainstream series don't become B movies merely because a sequel was poorly received.
    if t in B_DENY_TITLES:return True
    col=x.get("collection")
    collection=norm(col.get("name","")) if isinstance(col,dict) else ""
    if any(t==p or t.startswith(p+" ") or collection==p or collection.startswith(p+" ") for p in B_MAINSTREAM_PREFIXES):return True
    budget=x.get("budget") or 0
    revenue=x.get("revenue") or 0
    if budget>=10000000:return True
    if revenue>=100000000:return True
    return False
def b_user_favorite(x):
    return any(norm(x["title"])==title and abs(yr(x)-year)<=1 for title,year in B_USER_FAVORITES)
EXCLUDE={
"slasher":{"the silence of the lambs","se7en","twin peaks fire walk with me","red dragon","hannibal"},
"found-footage":{"sinister","sinister 2","cam","the ring","ring"},
"gore":{"the silence of the lambs","red dragon","se7en","the shining","psycho"},
"zombies":{"what we do in the shadows","hellraiser","army of darkness","the cabin in the woods"},
"psychological":{"the texas chain saw massacre","the texas chainsaw massacre"},
"supernatural":{"the return of the living dead","return of the living dead part ii","dawn of the dead","28 days later"},
"sci-fi-horror":{"neon genesis evangelion the end of evangelion"}
}
TV_DENY={"ghosts","percy jackson and the olympians","spare me great lord","jojo s bizarre adventure","dexter resurrection","dexter","dexter original sin"}
TV_KEEP={"supernatural","the vampire diaries","stranger things","twin peaks","american horror story","buffy the vampire slayer","from","the originals","the walking dead","the haunting of hill house","it","true blood","chucky","the strain","the institute","the haunting of bly manor","midnight mass","the midnight club","penny dreadful","hannibal","ash vs evil dead","the last of us","the terror","the fall of the house of usher","channel zero","evil","bates motel","the twilight zone","creepshow","tales from the crypt","interview with the vampire","the outsider","the mist","all of us are dead","kingdom","black summer","fear the walking dead","scream the tv series","slasher","the exorcist","castle rock","wolf creek","the walking dead dead city","the walking dead daryl dixon","the walking dead the ones who live"}
# Editorial category controls: a genre must describe the experience, not a passing scene.
GORE_PREFIX=("saw","terrifier","hostel","i spit on your grave","the texas chainsaw massacre","the texas chain saw massacre","texas chainsaw massacre","leatherface","wrong turn","the human centipede")
GORE_CORE=set("martyrs|inside|frontier s|frontiers|high tension|haute tension|a serbian film|cannibal holocaust|cannibal ferox|the green inferno|the last house on the left|day of the woman|the devil s rejects|house of 1000 corpses|3 from hell|31|the midnight meat train|the substance|the fly|the thing|the evil dead|evil dead|evil dead ii|evil dead rise|evil dead burn|braindead|dead alive|hellraiser|hellbound hellraiser ii|maniac|when evil lurks|the sadness|bone tomahawk|the girl next door|the loved ones|wolf creek|wolf creek 2|grotesque|the poughkeepsie tapes|the woman|the mutilator|blood feast|two thousand maniacs|the wizard of gore|the beyond|city of the living dead|zombie flesh eaters|splatter naked blood|the untold story|turistas|would you rather|the belko experiment|the collector|the collection|in a violent nature".split("|"))
ROW_DENY={
"gore":"dawn of the dead|night of the living dead|day of the dead|land of the dead|return of the living dead|the return of the living dead|zombieland|resident evil|the faculty|split|black swan|eraserhead|ready or not|the descent|silent hill|talk to me|backrooms|clayface|ravenous|smile|possession",
"found-footage":"talk to me|backrooms|exit 8|pulse|vacancy|the endless|good boy|the cleansing hour",
"slasher":"severance|suspiria|the black phone|black phone 2|the burbs|final destination|final destination 2|final destination 3|final destination 5|final destination bloodlines|the final destination|m3gan",
"zombies":"the evil dead|evil dead|evil dead ii|evil dead rise|evil dead burn|the wailing|suspiria|slither|shivers|the stuff|ravenous|the bay",
"psychological":"a quiet place|a quiet place part ii|a quiet place day one|nope",
"sci-fi-horror":"blade|blade ii|the rocky horror picture show|eraserhead",
"thriller-mystery":"halloween|a nightmare on elm street|train to busan|hellraiser|friday the 13th|28 days later|a quiet place part ii|the blair witch project|the conjuring",
"family-halloween":"luca|e t the extra terrestrial|nimona|the muppet christmas carol|a christmas carol|the spiderwick chronicles|a monster calls|addams family reunion",
"b-horror":"addams family reunion|you re next|may|breeder|it ends|final cut"
}
ROW_PREFIX_DENY={"gore","slasher","b-horror"}
ROW_KEEP={
"slasher":"halloween|halloween ii|halloween 4 the return of michael myers|halloween 5 the revenge of michael myers|halloween the curse of michael myers|halloween h20 20 years later|halloween kills|halloween ends|scream|scream 2|scream 3|scream 4|scream vi|scream 7|friday the 13th|a nightmare on elm street|black christmas|my bloody valentine|the prowler|the burning|the town that dreaded sundown",
"found-footage":"paranormal activity|paranormal activity 2|paranormal activity 3|paranormal activity 4|paranormal activity the marked ones|paranormal activity the ghost dimension|paranormal activity next of kin|grave encounters|grave encounters 2|the blair witch project|rec|rec 2|rec 3 genesis|rec 4 apocalypse|cloverfield|creep|creep 2|hell house llc|gonjiam haunted asylum|the taking of deborah logan",
"supernatural":"paranormal activity|paranormal activity 2|paranormal activity 3|paranormal activity 4|paranormal activity the marked ones|paranormal activity the ghost dimension|paranormal activity next of kin|grave encounters|grave encounters 2|sinister|the exorcist|the conjuring|the others|the ring|the grudge|insidious",
"zombies":"train to busan|28 days later|28 weeks later|28 years later|28 years later the bone temple|night of the living dead|dawn of the dead|day of the dead|shaun of the dead|zombieland|zombieland double tap|world war z|the return of the living dead",
"family-halloween":"coraline|frankenweenie|monster house|goosebumps|goosebumps 2 haunted halloween|hocus pocus|hocus pocus 2|halloweentown|casper|the nightmare before christmas|the addams family|addams family values|beetlejuice|beetlejuice beetlejuice|the witches|roald dahl s the witches|paranorman|haunted mansion|the haunted mansion|the little vampire|the house with a clock in its walls"
}
def row_denied(x,k):
    t=norm(x["title"]); deny=ROW_DENY.get(k,"").split("|")
    return t in deny or (k in ROW_PREFIX_DENY and any(t.startswith(p+" ") for p in deny if p))
def genre_fit(x,k,terms):
    t=norm(x["title"]);g=set(x.get("genres",[]));kw={norm(v) for v in x.get("keywords",[])}
    if row_denied(x,k):return 0,[]
    if k=="gore":
        if 16 in g:return 0,[]
        if t in GORE_CORE or any(t==p or t.startswith(p+" ") for p in GORE_PREFIX):return 1,["editorial gore/torture core"]
        strong=kw & {"torture porn","extreme horror","gorefest","splatter film","splatter","torture horror"}
        secondary=kw & {"gore","gory","dismemberment","mutilation","graphic violence","blood and gore","body horror"}
        if strong and (secondary or len(strong)>=2):return .85,sorted(strong|secondary)
        if kw & {"torture","sadism"} and len(secondary)>=2 and 35 not in g:return .78,sorted((kw & {"torture","sadism"})|secondary)
        if len(secondary)>=3 and 35 not in g and not kw & {"zombie","zombies","zombie apocalypse"}:return .72,sorted(secondary)
        return 0,[]
    if t in ROW_KEEP.get(k,"").split("|"):return 1,["editorial genre match"]
    p,h=match_terms(x,terms)
    if k=="psychological" and not kw.intersection({"psychological horror","psychological thriller","psychological terror","unreliable narrator","mental breakdown","gaslighting"}) and len(kw.intersection({"paranoia","hallucination","psychosis","descent into madness"}))<2:return 0,[]
    if k=="supernatural" and not kw.intersection({"supernatural horror","ghost","haunted house","haunting","demonic possession","demon","exorcism","evil spirit","paranormal","witchcraft","curse","possessed"}) and p<8:return 0,[]
    if k=="found-footage" and not kw.intersection({"found footage","screenlife","mockumentary","handheld camera"}):return 0,[]
    if k=="slasher" and not kw.intersection({"slasher","masked killer","stalk and slash","slasher killer"}) and p<10:return 0,[]
    if k=="zombies" and not kw.intersection({"zombie","zombies","zombie apocalypse","living dead","rage virus","zombie infection"}) and p<10:return 0,[]
    if k=="monsters" and not kw.intersection({"monster","creature feature","killer animal","giant monster","shark","werewolf","vampire","giant spider","mutant creature","sea monster","giant insect","creature"}) and p<8:return 0,[]
    return (min(1,.42+p*.065),h) if p>=(5 if k in {"slasher","found-footage","zombies","psychological"} else 4) else (0,[])
def kw_thriller(x):
    return bool({norm(v) for v in x.get('keywords',[])} & {'psychological thriller','mystery','investigation','serial killer','detective','suspense','whodunit','conspiracy'})
def family_fit(x):
    t=norm(x["title"]);g=set(x.get("genres",[]))
    if row_denied(x,"family-halloween"):return 0
    if t in ROW_KEEP["family-halloween"].split("|") or t.startswith("scooby doo"):return 1
    if 10751 not in g:return 0
    kw={norm(v) for v in x.get("keywords",[])}
    p,h=match_terms(x,"halloween|haunted house|witch|ghost|vampire|werewolf|spooky|trick or treat|frankenstein|scooby doo")
    return min(1,.50+p*.04) if p>=5 and (kw.intersection({"halloween","haunted house","witch","ghost","vampire","werewolf","trick or treat","frankenstein"}) or t.startswith("scooby doo") or t.startswith("hotel transylvania") or t.startswith("monster high")) else 0
def classify(x):
    g=set(x.get("genres",[]));n=x.get("vote_count",0);v=x.get("vote_average",0);y=yr(x);f=x.get("evidence",[])
    general,b,editorial,manual=source_counts(x)
    fit={};why={};t=norm(x["title"])
    if not x.get("poster") or not x.get("overview") or y<1900 or y>dt.date.today().year:return fit,why
    family=family_fit(x)
    # TMDB TV has no standard horror genre. Demand specific horror evidence.
    tvstrong=match_terms(x,"horror|supernatural horror|ghost|haunted house|demonic possession|zombie|vampire|werewolf|slasher|monster|serial killer|paranormal")[0]
    if x["type"]=="series":
        if t in TV_DENY or g.intersection({16,10751,10762}):return fit,why
        strong=match_terms(x,"horror|supernatural horror|haunted house|demonic possession|zombie|zombie apocalypse|vampire|werewolf|slasher|paranormal horror|body horror|horror anthology")[0]
        if n>=10 and v>=5.5 and (t in TV_KEEP or (strong>=5 and tvstrong>=6 and g.intersection({18,9648,10765}) and (35 not in g or strong>=10))):
            fit["horror-series"]=min(1,.5+max(strong,10 if t in TV_KEEP else 0)*.05)
        return fit,why
    if blocked_horror_title(x) or not feature_eligible(x):return fit,why
    if family_only(x):
        if family and n>=10 and v>=4.8:
            fit["family-halloween"]=family
        return fit,why
    horror=27 in g or general>0 or b>0 or editorial>0 or manual or b_user_favorite(x) or b_example(x) or x["id"] in B_ONLY
    if family and n>=10 and v>=4.8:
        fit["family-halloween"]=family
    if not horror or (16 in g and x.get("language")=="ja"):return fit,why
    # General categories have higher quality standards than B Horror.
    good=(n>=50 and v>=5.5) or (n>=25 and v>=6.3) or (y<1970 and n>=20 and v>=6.0) or (general>0 and n>=10 and v>=5.0)
    if x["id"] in B_ONLY:good=False
    if good:
        era="pre-1970" if y<1970 else "1970-1994" if y<1995 else "1995-2009" if y<2010 else "2010-present"
        fit[era]=1
        for key,terms in TERMS.items():
            if key=="family-halloween":continue
            if key in EXCLUDE and t in EXCLUDE[key]:continue
            gf,h=genre_fit(x,key,terms)
            if gf:
                fit[key]=gf;why[key]=h
        if 878 in g and t not in EXCLUDE["sci-fi-horror"] and not row_denied(x,"sci-fi-horror") and "zombies" not in fit and not t.startswith("resident evil"):fit["sci-fi-horror"]=.95
        if 35 in g:fit["comedy-horror"]=.95
        if (53 in g or 9648 in g) and not row_denied(x,"thriller-mystery"):fit["thriller-mystery"]=.88 if 9648 in g or kw_thriller(x) else .65
        if x.get("collection"):fit["franchises"]=.95
    cp,h=match_terms(x,CAMP)
    style,style_hits=match_terms(x,B_STYLE)
    creature,creature_hits=match_terms(x,B_CREATURE)
    budget=x.get("budget") or 0
    revenue=x.get("revenue") or 0
    explicit=b+editorial+int(manual)>0
    small=0<budget<5000000
    modest=0<budget<10000000
    curated=b_example(x) or x["id"] in B_ONLY
    # Generic gore, a summer-camp setting, low ratings, or a shark keyword alone are not enough.
    # Unknown budget is not treated as low budget; require positive style/evidence instead.
    genuine=(explicit or curated or style>=5 or
             (small and cp>=5) or
             (modest and creature>=5 and cp>=8) or
             (budget==0 and creature>=5 and (cp>=10 or style>=3)) or
             (budget==0 and yr(x)<1980 and creature>=5 and cp>=5))
    approved_low=(b>=2 or (b>0 and editorial>0) or manual or curated)
    if not b_blocked(x) and not row_denied(x,"b-horror") and genuine and ((v>=3 and n>=10) or (approved_low and n>=5)):
        cf=min(1,.46+min(.28,style*.035)+min(.12,cp*.012)+(.19 if explicit else 0)+(.08 if small else 0)+(.12 if curated else 0))
        if general and not explicit and not curated and style<5:cf-=.12
        if v>=4 or explicit or curated or style>=5 or (small and cp>=8):
            fit["b-horror"]=max(.2,cf)
            why["b-horror"]=sorted(set(h+style_hits+creature_hits+(["editorial B Horror crossover"] if curated else [])))
    if b_user_favorite(x):
        fit["b-horror"]=1.0
        why["b-horror"]=["user-curated B Horror favorite"]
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
            exact=[x for x in a if yr(x)==year]
            if len(exact)==1:a=exact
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
    for title,year in sorted(B_USER_FAVORITES):
        existing=[x for x in data if x["type"]=="movie" and b_user_favorite(x)]
        if not existing:
            result=api("search/movie",query=title) or {}
            candidates=[x for x in result.get("results",[]) if norm(x.get("title",""))==title and str(x.get("release_date",""))[:4].isdigit() and abs(int(x["release_date"][:4])-year)<=1]
            exact=[x for x in candidates if str(x["release_date"])[:4]==str(year)]
            if len(exact)==1:candidates=exact
            if len(candidates)==1:
                z=detail("movie",candidates[0],["user-curated-b-favorite"])
                if z:data.append(z);existing=[z]
        assert len(existing)==1, f"Cannot uniquely resolve user B Horror favorite {title} ({year})"
        if "user-curated-b-favorite" not in existing[0]["evidence"]:existing[0]["evidence"].append("user-curated-b-favorite")
    return unresolved
def curate_franchises(data):
    config=json.loads(Path(__file__).with_name("franchise_runs.json").read_text())
    resolved=[];missing=[];published=[];used=set()
    for group in config["groups"]:
        members=[];unresolved=[]
        for item in group["titles"]:
            title=item["title"];year=item["year"];imdb=item.get("imdb")
            def matches_item(x):
                return x["type"]=="movie" and (x["id"]==imdb if imdb else norm(title) in {norm(x["title"]),norm(x.get("original_title") or "")} and abs(yr(x)-year)<=1)
            candidates=[x for x in data if matches_item(x)]
            exact=[x for x in candidates if yr(x)==year]
            if len(exact)==1:candidates=exact
            if len(candidates)!=1:
                if imdb:
                    found=(api(f"find/{imdb}",external_source="imdb_id") or {}).get("movie_results",[])
                else:
                    found=[x for x in (api("search/movie",query=title) or {}).get("results",[]) if norm(x.get("title",""))==norm(title) and str(x.get("release_date",""))[:4].isdigit() and abs(int(x["release_date"][:4])-year)<=1]
                exact=[x for x in found if str(x["release_date"])[:4]==str(year)]
                if len(exact)==1:found=exact
                if len(found)==1:
                    z=detail("movie",found[0],["editorial-franchise-member"])
                    if z and matches_item(z):
                        existing=next((x for x in data if x["id"]==z["id"]),None)
                        if existing:candidates=[existing]
                        else:data.append(z);candidates=[z]
            if len(candidates)!=1:
                unresolved.append(title);continue
            x=candidates[0]
            try:released=dt.date.fromisoformat(x.get("date",""))<=dt.date.today()
            except (TypeError,ValueError):released=False
            if (group["name"].startswith("Resident Evil") and 16 in x.get("genres",[])) or not released or blocked_horror_title(x) or family_only(x) or not feature_eligible(x) or not x.get("poster") or not x.get("overview") or x["id"] in B_ONLY:
                unresolved.append(title);continue
            members.append(x)
        if unresolved or len(members)<(2 if group["allow_two"] else 3) or len({x["id"] for x in members})!=len(members) or any(x["id"] in used for x in members):
            missing.append({"group":group["name"],"unresolved":unresolved,"resolved_count":len(members),"expected_count":len(group["titles"])});continue
        published.append({"name":group["name"],"count":len(members),"titles":[{"id":x["id"],"title":x["title"],"year":yr(x)} for x in members]})
        resolved.extend(members);used.update(x["id"] for x in members)
    assert any(g["name"]=="Hannibal Lecter" and g["count"]==5 for g in published),"All five Hannibal films must resolve"
    assert len(published)>=12, "Too few complete editorial franchise runs"
    return resolved,published,missing

def main():
    p=argparse.ArgumentParser();p.add_argument("--source",required=True);p.add_argument("--out",default="refined");p.add_argument("--weekly-state",default="data/weekly-state.json");p.add_argument("--scheduled",action="store_true");a=p.parse_args()
    with gzip.open(a.source,"rt",encoding="utf-8") as f:data=json.load(f)
    unresolved=enrich(data)
    data={x["id"]:x for x in data};data=list(data.values())
    excluded=[x for x in data if blocked_horror_title(x)]
    data=[x for x in data if not blocked_horror_title(x)]
    franchise_members,franchise_groups,franchise_missing=curate_franchises(data)
    for x in data:x["fits"],x["fit_evidence"]=classify(x)
    pools={}
    targets={"horror-series":250,"pre-1970":200,"1970-1994":450,"1995-2009":450,"2010-present":650,"b-horror":300,"franchises":450,"slasher":400,"supernatural":400,"found-footage":300,"monsters":350,"gore":180,"sci-fi-horror":300,"zombies":250,"thriller-mystery":400,"comedy-horror":300,"psychological":300,"family-halloween":180}
    for k,_ in ROWS[3:]:
        candidates=[x for x in data if k in x["fits"]]
        pools[k]=sorted(candidates,key=lambda x:(-(era_score(x) if k in ERAS else score(x,x["fits"][k],k=="b-horror")),x["id"]))[:targets[k]]
    # Editorial groups, not individual quality gates; no partial collections.
    pools["franchises"]=franchise_members
    # Preserve the week's ranked pools, not just the random seed.
    # Explicit editorial pushes always rerank; scheduled refreshes reuse valid rows.
    week_key=str(dt.date.today().isocalendar()[:2])
    state_path=Path(a.weekly_state)
    state=json.loads(state_path.read_text()) if state_path.exists() else {}
    reuse=a.scheduled and state.get("week")==week_key
    reused=[]
    if reuse:
        byid={x["id"]:x for x in data}
        for k,row in pools.items():
            if k=="franchises":continue
            old=state.get("ranked",{}).get(k,[])
            if old and all(i in byid and k in byid[i].get("fits",{}) for i in old):
                pools[k]=[byid[i] for i in old]
                reused.append(k)
    if {"zombies","sci-fi-horror"} & set(reused) and not {"zombies","sci-fi-horror"}.issubset(reused):
        for k in ("zombies","sci-fi-horror"):
            pools[k]=sorted((x for x in data if k in x["fits"]),key=lambda x:(-score(x,x["fits"][k]),x["id"]))[:targets[k]]
            if k in reused:reused.remove(k)
    weekly_ranked={k:[x["id"] for x in row] for k,row in pools.items()}
    # B Horror has no fixed head. Preserve ranking for review, not presentation.
    b_ranked=list(pools["b-horror"])
    assert all(not b_blocked(x) for x in b_ranked)
    assert len(b_ranked)>=10
    assert any(b_user_favorite(x) for x in b_ranked[:10]),"User B Horror favorite must rank in top 10"
    b_rng=random.Random("b-discovery:"+str(dt.date.today().isocalendar()[:2]))
    b_rng.shuffle(pools["b-horror"])
    rng=random.Random(str(dt.date.today()))
    # Reserve 5% for B Horror discovery, including titles below the ranked top 22%.
    # Do not count overlapping B Horror titles again in the general pool.
    b_ids={x["id"] for x in b_ranked}
    b_top_count=math.ceil(len(b_ranked)*.25)
    b_top=b_ranked[:b_top_count]
    b_deep=b_ranked[b_top_count:]
    assert len(b_top)>=DAILY_B_TOP and len(b_deep)>=DAILY_B_DEEP
    b_daily=rng.sample(b_top,DAILY_B_TOP)+rng.sample(b_deep,DAILY_B_DEEP)
    b_top_ids={x["id"] for x in b_top}
    b_deep_ids={x["id"] for x in b_deep}
    buckets=[[x for x in row[:max(1,math.ceil(len(row)*.22))] if x["id"] not in b_ids and x["type"]=="movie"] for k,row in pools.items() if k not in {"franchises","family-halloween","b-horror","horror-series"} and row]
    for bucket in buckets:rng.shuffle(bucket)
    rng.shuffle(buckets)
    daily=list(b_daily);seen={x["id"] for x in daily}
    while len(daily)<DAILY_TARGET and any(buckets):
        for bucket in buckets:
            while bucket and bucket[0]["id"] in seen:bucket.pop(0)
            if bucket and len(daily)<DAILY_TARGET:
                x=bucket.pop(0);daily.append(x);seen.add(x["id"])
    rng.shuffle(daily)
    assert len(daily)==DAILY_TARGET and all(x["type"]=="movie" for x in daily)
    assert sum(x["id"] in b_ids for x in daily)==DAILY_B_TARGET
    assert sum(x["id"] in b_top_ids for x in daily)==DAILY_B_TOP
    assert sum(x["id"] in b_deep_ids for x in daily)==DAILY_B_DEEP
    # Curated admission and weekly shuffle within editorial tiers.
    must_config=json.loads(Path(__file__).with_name("must_watch_essentials.json").read_text())
    selected=[[],[],[]];must_missing=[];used=set()
    for i,(title,year) in enumerate(must_config["titles"]):
        imdb=must_config.get("imdb_overrides",{}).get(f"{title}|{year}")
        candidates=[x for x in data if x["type"]=="movie" and x["id"] not in GLOBAL_EXCLUDE and (x["id"]==imdb if imdb else norm(title) in {norm(x["title"]),norm(x.get("original_title") or x["title"])} and abs(yr(x)-year)<=1)]
        exact=[x for x in candidates if yr(x)==year]
        if len(exact)==1:candidates=exact
        if len(candidates)!=1:
            if imdb:
                found=(api(f"find/{imdb}",external_source="imdb_id") or {}).get("movie_results",[])
            else:
                found=[x for x in (api("search/movie",query=title) or {}).get("results",[]) if norm(x.get("title",""))==norm(title) and str(x.get("release_date",""))[:4].isdigit() and abs(int(x["release_date"][:4])-year)<=1]
            exact=[x for x in found if str(x["release_date"])[:4]==str(year)]
            if len(exact)==1:found=exact
            if len(found)==1:
                z=detail("movie",found[0],["editorial-must-watch"])
                if z and z["id"] not in GLOBAL_EXCLUDE and (not imdb or z["id"]==imdb):
                    existing=next((x for x in data if x["id"]==z["id"]),None)
                    if existing:candidates=[existing]
                    else:
                        z["fits"],z["fit_evidence"]=classify(z)
                        data.append(z);candidates=[z]
        if len(candidates)!=1:
            must_missing.append([title,year]);continue
        x=candidates[0]
        if x["id"] in used or blocked_horror_title(x) or family_only(x) or not x.get("poster") or not x.get("overview"):
            must_missing.append([title,year]);continue
        used.add(x["id"])
        tier=0 if i<must_config["protected_count"] else 1 if i<must_config["middle_end"] else 2
        selected[tier].append(x)
    head=selected[0]
    week=random.Random("must-essential-mixed-v2:"+week_key)
    week.shuffle(selected[1]);week.shuffle(selected[2])
    first=head+selected[1][:max(0,60-len(head))]
    rest=selected[1][max(0,60-len(head)):]
    week.shuffle(first)
    must=first+rest+selected[2]
    assert {x["id"] for x in head}<={x["id"] for x in must[:60]}
    old_must=state.get("must",[])
    if reuse and state.get("must_rotation")==2 and len(old_must)==len(must) and set(old_must)=={x["id"] for x in must} and {x["id"] for x in head}<=set(old_must[:60]):
        byid={x["id"]:x for x in must}
        must=[byid[i] for i in old_must]
        reused.append("must-watch")
    assert 130<=len(must)<=len(must_config["titles"])
    assert all(x["type"]=="movie" for x in must)
    def recent(x):
        if blocked_horror_title(x) or family_only(x):return None
        if x["type"]=="series" and "horror-series" not in x["fits"]:return None
        if x["type"]=="movie" and (27 not in x.get("genres",[]) or not feature_eligible(x) or x["id"] in B_ONLY):return None
        if x["vote_count"]<3 and x["popularity"]<5:return None
        if not x.get("poster") or not x.get("overview"):return None
        dates=[x.get("date")]
        if x["type"]=="series" and "horror-series" in x["fits"]:dates.append(x.get("last_air_date"))
        ages=[]
        for d in dates:
            try:ages.append((dt.date.today()-dt.date.fromisoformat(d)).days)
            except (ValueError,TypeError):pass
        age=min([d for d in ages if d>=0],default=999)
        if age>183 or (x["vote_count"]>=3 and x["vote_average"]<4.5):return None
        # Older discoveries need stronger audience support, not merely an eligible date.
        if age>84 and (x["vote_count"]<5 or x["vote_average"]<5.2):return None
        if age>120 and (x["vote_count"]<10 or x["vote_average"]<5.5):return None
        return (4 if age<=14 else 2.5 if age<=28 else 1.3 if age<=56 else .6 if age<=84 else .25 if age<=120 else 0)+score(x)*2+.25*math.log10(x["popularity"]+1)
    # US home release or watch-provider evidence. No theatrical-only filler.
    held=[]
    def home_available(x):
        if x["type"]=="series":return True
        d=api(f"movie/{x['tmdb_id']}/release_dates") or {}
        for country in d.get("results",[]):
            if country.get("iso_3166_1")!="US":continue
            for release in country.get("release_dates",[]):
                day=release.get("release_date","")[:10]
                if release.get("type") in (4,5,6) and day and day<=str(dt.date.today()):return True
        providers=(api(f"movie/{x['tmdb_id']}/watch/providers") or {}).get("results",{}).get("US",{})
        return any(providers.get(k) for k in ("flatrate","free","ads","rent","buy"))
    recent_pool=sorted(((v,x) for x in data if (v:=recent(x)) is not None),key=lambda a:(-a[0],a[1]["id"]))
    new=[]
    for _,x in recent_pool:
        if len(new)>=100:break
        if home_available(x):new.append(x)
        else:held.append(x["title"])
    rows={"new-trending":new,"daily-shuffle":daily,"must-watch":must,**pools}
    assert list(rows)==[k for k,_ in ROWS] and all(rows.values())
    assert not any(blocked_horror_title(x) for row in rows.values() for x in row)
    assert not any(family_only(x) for k,row in rows.items() if k!="family-halloween" for x in row)
    assert all(feature_eligible(x) for row in rows.values() for x in row)
    assert not any(x["id"] in B_ONLY for k,row in rows.items() if k not in {"b-horror","daily-shuffle"} for x in row)
    assert len(daily)==DAILY_TARGET and 130<=len(must)<=len(must_config["titles"])
    assert all(len(r)==len({x["id"] for x in r}) for r in rows.values())
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    with gzip.open(out/"horror-master.json.gz","wt",encoding="utf-8") as f:json.dump(data,f,ensure_ascii=False,separators=(",",":"))
    (out/"weekly-state.json").write_text(json.dumps({"week":week_key,"must_rotation":2,"ranked":weekly_ranked,"must":[x["id"] for x in must]},separators=(",",":")))
    (out/"catalogs.json").write_text(json.dumps({k:[x["id"] for x in r] for k,r in rows.items()}))
    preview={k:[{"id":x["id"],"title":x["title"],"year":yr(x),"rating":x["vote_average"],"votes":x["vote_count"],"score":round(era_score(x) if k in ERAS else score(x,x["fits"].get(k,1),k=="b-horror"),4),"fit_evidence":x["fit_evidence"].get(k,[]),"fan_sources":[f for f in x["evidence"] if f.startswith(("fan-poll:","b-fan:","general:","b:","b-editorial:","editorial-"))]} for x in row[:50]] for k,row in rows.items()}
    (out/"category-review").mkdir(exist_ok=True)
    for k,row in rows.items():
        (out/"category-review"/(k+".json")).write_text(json.dumps([{"title":x["title"],"id":x["id"],"year":yr(x),"rating":x["vote_average"],"votes":x["vote_count"],"genres":x.get("genres",[]),"fit":x["fits"].get(k,0),"evidence":x["fit_evidence"].get(k,[])} for x in row],ensure_ascii=False,separators=(",",":")))
    assert not any(row_denied(x,k) for k,row in rows.items() for x in row if k in ROW_DENY)
    assert all(genre_fit(x,"gore",TERMS["gore"])[0]>0 for x in rows["gore"])
    assert not ({x["id"] for x in rows["zombies"]} & {x["id"] for x in rows["sci-fi-horror"]})
    (out/"franchise-review.json").write_text(json.dumps({"groups":franchise_groups,"omitted_incomplete_groups":franchise_missing},ensure_ascii=False,indent=2))
    (out/"must-watch-full-review.json").write_text(json.dumps([{"id":x["id"],"title":x["title"],"year":yr(x),"rating":x["vote_average"]} for x in must],ensure_ascii=False,indent=2))
    (out/"top50-review.json").write_text(json.dumps(preview,ensure_ascii=False,indent=2))
    audit={"refresh_date":str(dt.date.today()),"weekly_key":week_key,"weekly_reused":reused,"scheduled_refresh":a.scheduled,"master":len(data),"global_exclusions":GLOBAL_EXCLUDE,"b_only":B_ONLY,"family_animation_only":True,"demon_slayer_franchise_excluded":True,"feature_min_runtime":60,"era_weights":{"rating":40,"vote_volume":25,"fan_evidence":25,"cult":10},"genre_weights":{"rating":25,"vote_volume":20,"fit":40,"fan_evidence":10,"cult":5},"excluded_from_master":len(excluded),"unique_visible":len({x["id"] for r in rows.values() for x in r}),"counts":{k:len(r) for k,r in rows.items()},"b_fan_or_editorial":sum(sum(source_counts(x)[1:3])>0 for x in pools["b-horror"]),"b_ranked_top50_fan_or_editorial":sum(sum(source_counts(x)[1:3])>0 for x in b_ranked[:50]),"b_discovery_top50_fan_or_editorial":sum(sum(source_counts(x)[1:3])>0 for x in pools["b-horror"][:50]),"b_shuffle_from_below_ranked_top22pct":sum(x["id"] in {z["id"] for z in b_ranked[math.ceil(len(b_ranked)*.22):]} for x in daily),"b_horror_weekly_rotation":True,"b_daily_shuffle_count":sum(x["id"] in b_ids for x in daily),"daily_shuffle_movie_only":True,"daily_shuffle_series_count":sum(x["type"]=="series" for x in daily),"b_style_filter":True,"franchise_group_count":len(franchise_groups),"franchise_missing":franchise_missing,"franchise_counts":{g["name"]:g["count"] for g in franchise_groups},"b_pool_size":len(b_ranked),"b_examples_in_pool":[x["title"] for x in b_ranked if b_example(x)],"b_user_favorites":[{"title":x["title"],"rank":i+1} for i,x in enumerate(b_ranked) if b_user_favorite(x)],"daily_shuffle_target":DAILY_TARGET,"b_daily_shuffle_target":DAILY_B_TARGET,"b_daily_top25_count":sum(x["id"] in b_top_ids for x in daily),"b_daily_lower75_count":sum(x["id"] in b_deep_ids for x in daily),"must_watch_admission":"curated_essentials","must_watch_missing":must_missing,"must_watch_requested":len(must_config["titles"]),"must_watch_protected":len(head),"must_watch_protected_window":60,"must_watch_fixed_positions":0,"must_watch_tier_counts":[len(t) for t in selected],"new_trending_max_age_days":183,"new_trending_target":100,"home_release_held":held,"unresolved_supplemental":unresolved,"general_source_titles":sum(source_counts(x)[0]>0 for x in data)}
    (out/"b-horror-ranked-review.json").write_text(json.dumps([{"id":x["id"],"title":x["title"],"rating":x["vote_average"],"score":round(score(x,x["fits"]["b-horror"],True),4)} for x in b_ranked],indent=2))
    (out/"audit.json").write_text(json.dumps(audit,indent=2))
    print(json.dumps(audit,indent=2))
    for k,row in rows.items():print(k,":"," | ".join(f"{x['title']} ({x['vote_average']:.1f})" for x in row[:15]))
if __name__=="__main__":main()
