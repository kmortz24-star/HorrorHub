"""Build and validate catalog-only Horror Hub TEST from reviewed catalogs."""
import argparse, gzip, json, re, shutil
from pathlib import Path
from rank_horror import ROWS, GLOBAL_EXCLUDE, B_ONLY, feature_eligible, blocked_horror_title, family_only, b_blocked, DAILY_TARGET, DAILY_B_TARGET, DAILY_B_TOP, DAILY_B_DEEP
PAGE=100
POSTER="https://btttr.cc/poster-a/imdb/poster-default/{id}.jpg?tag=none&rs=IM"
def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(obj,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
def build(source,out):
    with gzip.open(source/"horror-master.json.gz","rt",encoding="utf-8") as f:master=json.load(f)
    byid={x["id"]:x for x in master}
    assert len(byid)==len(master)
    catalogs=json.loads((source/"catalogs.json").read_text())
    assert list(catalogs)==[k for k,_ in ROWS]
    assert not any(i in GLOBAL_EXCLUDE for ids in catalogs.values() for i in ids)
    root=out/"test"
    manifest={"id":"com.kevin.horrorhub.test","version":"0.2.8","name":"Horror Hub TEST","description":"Curated horror discovery catalogs. No streams. This product uses the TMDB API but is not endorsed or certified by TMDB.","resources":["catalog"],"types":["movie","series","all"],"idPrefixes":["tt"],"catalogs":[]}
    artwork=Path("ChatGPT Image Sep 7, 2026, 08_24_49 PM.png")
    if artwork.is_file():
        root.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(artwork,root/"logo.png")
        manifest["logo"]="https://kmortz24-star.github.io/HorrorHub/test/logo.png"
    audit={}
    for slug,name in ROWS:
        kind="all" if slug in {"new-trending","daily-shuffle"} else "series" if slug=="horror-series" else "movie"
        ids=catalogs[slug]
        assert ids and len(ids)==len(set(ids))
        metas=[]
        for i in ids:
            x=byid[i]
            assert feature_eligible(x)
            assert not blocked_horror_title(x)
            assert slug!="b-horror" or not b_blocked(x)
            assert not family_only(x) or slug=="family-halloween"
            assert i not in B_ONLY or slug in {"b-horror","daily-shuffle"}
            assert re.fullmatch(r"tt\d+",i) and x["type"] in ("movie","series")
            assert kind=="all" or kind==x["type"]
            m={"id":i,"type":x["type"],"name":x["title"],"poster":POSTER.format(id=i),"posterShape":"poster","genres":["Horror"]}
            if x.get("date"):m["releaseInfo"]=x["date"][:4]
            metas.append(m)
        manifest["catalogs"].append({"type":kind,"id":slug,"name":name,"extra":[{"name":"skip","isRequired":False}]})
        base=root/"catalog"/kind
        write(base/(slug+".json"),{"metas":metas[:PAGE]})
        for skip in range(0,((len(metas)+99)//100+1)*100,50):
            write(base/slug/("skip="+str(skip)+".json"),{"metas":metas[skip:skip+PAGE]})
        reconstructed=json.loads((base/(slug+".json")).read_text())["metas"]
        for skip in range(PAGE,len(metas),PAGE):
            reconstructed+=json.loads((base/slug/("skip="+str(skip)+".json")).read_text())["metas"]
        assert reconstructed==metas
        audit[slug]={"count":len(metas),"movies":sum(m["type"]=="movie" for m in metas),"series":sum(m["type"]=="series" for m in metas),"first_five":[m["name"] for m in metas[:5]]}
    f_review=json.loads((source/"franchise-review.json").read_text())
    assert catalogs["franchises"]==[x["id"] for group in f_review["groups"] for x in group["titles"]]
    assert all(g["count"]>=3 or g["name"] in {"IT – two-part adaptation","The Shining – direct sequel"} for g in f_review["groups"])
    assert not set(catalogs["zombies"]) & set(catalogs["sci-fi-horror"])
    assert len(manifest["catalogs"])==21
    assert audit["daily-shuffle"]["count"]==DAILY_TARGET
    must_config=json.loads(Path(__file__).with_name("must_watch_essentials.json").read_text())
    assert 130<=audit["must-watch"]["count"]<=len(must_config["titles"])
    assert audit["must-watch"]["series"]==0
    assert audit["daily-shuffle"]["movies"]==DAILY_TARGET and audit["daily-shuffle"]["series"]==0
    # Retain the existing all/daily-shuffle endpoint for installed Nuvio profiles.
    assert audit["new-trending"]["count"]<=100
    assert len(set(catalogs["b-horror"]) & set(catalogs["daily-shuffle"]))==DAILY_B_TARGET
    b_ranked=json.loads((source/"b-horror-ranked-review.json").read_text())
    from math import ceil
    top={x["id"] for x in b_ranked[:ceil(len(b_ranked)*.25)]}
    deep={x["id"] for x in b_ranked[ceil(len(b_ranked)*.25):]}
    assert len(set(catalogs["daily-shuffle"]) & top)==DAILY_B_TOP
    assert len(set(catalogs["daily-shuffle"]) & deep)==DAILY_B_DEEP
    print("PASS: Daily Shuffle exactly 190 general + 6 top-quarter B Horror + 4 deeper B Horror")
    write(root/"manifest.json",manifest)
    write(root/"audit.json",{"catalogs":audit,"master":len(master),"unique_visible":len({i for ids in catalogs.values() for i in ids}),"client_compatibility_untested":True})
    write(root/"credits.json",{"TMDB":"This product uses the TMDB API but is not endorsed or certified by TMDB.","TMDB_url":"https://www.themoviedb.org/","note":"Editorial catalog only; no streams."})
    (out/".nojekyll").touch()
    (out/"index.html").write_text('<!doctype html><meta charset="utf-8"><title>Horror Hub TEST</title><h1>Horror Hub TEST</h1><p><a href="test/manifest.json">Test manifest</a> · <a href="test/audit.json">Catalog audit</a> · <a href="test/credits.json">Credits</a></p><p>This product uses the TMDB API but is not endorsed or certified by TMDB.</p>',encoding="utf-8")
    print(json.dumps(audit,ensure_ascii=False,indent=2))
    print("PASS: 21 catalogs, unique valid IDs, content types, pagination reconstructed. Client compatibility untested.")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,default=Path("site"));a=p.parse_args();build(a.source,a.out)
