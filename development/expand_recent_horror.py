"""Extend recent discovery to six months without treating all recent candidates as eligible."""
import argparse, concurrent.futures, datetime as dt, gzip, json
from pathlib import Path
from scan_horror import api, detail
from rank_horror import GLOBAL_EXCLUDE, blocked_horror_title
TODAY=dt.date.today()
START=TODAY-dt.timedelta(days=183)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--source",required=True)
    p.add_argument("--out",required=True)
    p.add_argument("--scheduled",action="store_true")
    p.add_argument("--weekly-state",default="data/weekly-state.json")
    a=p.parse_args()
    with gzip.open(a.source,"rt",encoding="utf-8") as f:master={x["id"]:x for x in json.load(f)}
    previous=len(master)
    by_tmdb={(("tv" if x["type"]=="series" else "movie"),x["tmdb_id"]):x for x in master.values()}
    candidates={}
    state_path=Path(a.weekly_state)
    state=json.loads(state_path.read_text()) if state_path.exists() else {}
    full=not a.scheduled or state.get("week")!=str(TODAY.isocalendar()[:2])
    def collect(kind,params,pages):
        for page in range(1,pages+1):
            d=api("discover/"+kind,include_adult="false",page=page,**params) or {}
            for x in d.get("results",[]):
                candidates[(kind,x["id"])]=x
            if page>=d.get("total_pages",0):break
    # Independent age bands to avoid discovery being dominated by this week's movies.
    for lo,hi in [(0,28),(29,84),(85,120),(121,183)]:
        base={"with_genres":"27","primary_release_date.gte":str(TODAY-dt.timedelta(days=hi)),"primary_release_date.lte":str(TODAY-dt.timedelta(days=lo))}
        collect("movie",{**base,"sort_by":"popularity.desc","vote_count.gte":3 if lo==0 else 5},6 if full or lo==0 else 2)
        if lo>0 and full:
            collect("movie",{**base,"sort_by":"vote_average.desc","vote_count.gte":10,"vote_average.gte":5.5},3)
    # Include returning TV, while leaving the stronger horror-series admission test intact.
    for key in (12339,161261,12377,256183,295907,3358,3133,12564):
        collect("tv",{"with_keywords":str(key),"air_date.gte":str(START),"air_date.lte":str(TODAY),"vote_count.gte":5,"sort_by":"popularity.desc"},2)
    for k,x in by_tmdb.items():
        if x["type"]=="series" and "horror-series" in x.get("fits",{}):
            candidates.setdefault(k,{"id":x["tmdb_id"]})
    # Rotate established titles in small daily batches for ratings and metadata.
    if a.scheduled:
        older=sorted((k for k,x in by_tmdb.items() if k not in candidates and x["type"]=="movie"),key=lambda k:k[1])
        if older:
            offset=(TODAY.toordinal()*120)%len(older)
            for k in (older+older)[offset:offset+min(120,len(older))]:candidates.setdefault(k,{"id":k[1]})
    def enrich(pair):
        (kind,tid),item=pair
        old=by_tmdb.get((kind,tid))
        flags=sorted(set((old or {}).get("evidence",[])+["recent-six-month-scan"]))
        return detail(kind,item,flags)
    updated=added=0
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as ex:
        for x in ex.map(enrich,candidates.items()):
            if not x or blocked_horror_title(x):continue
            if x["id"] in master:
                x["evidence"]=sorted(set(x["evidence"]+master[x["id"]].get("evidence",[])))
                updated+=1
            else:added+=1
            master[x["id"]]=x
    for i in list(master):
        if blocked_horror_title(master[i]):master.pop(i,None)
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
    with gzip.open(out,"wt",encoding="utf-8") as f:json.dump(sorted(master.values(),key=lambda x:x["id"]),f,ensure_ascii=False,separators=(",",":"))
    print(json.dumps({"recent_window_days":183,"full_weekly_scan":full,"candidates_checked":len(candidates),"master_before":previous,"updated":updated,"added":added,"master_after":len(master)}))
if __name__=="__main__":main()
