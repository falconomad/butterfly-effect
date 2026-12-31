import sys,csv,httpx,time,re
from datetime import datetime,UTC
sys.path.insert(0, 'src')
from globalintel.sources import feeds
ok=set(sys.argv[2:]) 
for line in open(sys.argv[1]):
    n,p,c,k,u=line.rstrip('\n').split('\t'); h=re.sub(r'https?://','',u).split('/')[0]
    if ok and not any(h==o or h.endswith('.'+o) for o in ok): continue
    t=time.time()
    try:
        r=httpx.get(u,timeout=30,follow_redirects=True,headers={"User-Agent":"global-intelligence-research/0.1"})
        it=[];e=''
        if r.status_code==200:
            try: it=feeds.items(r.content)
            except Exception as x: e=type(x).__name__+str(x)[:50]
        ts=[]
        for i in it:
            try: ts.append(feeds.moment(i['time']))
            except Exception as x: e='time '+str(x)[:40]
        age=(datetime.now(UTC)-max(ts)).total_seconds()/3600 if ts else None
        span=(max(ts)-min(ts)).days if ts else None
        print(n,r.status_code,len(it),'age_h',age and round(age,1),'span_d',span,f'{time.time()-t:.1f}s',e,r.headers.get('content-type','')[:25],'|',(it[0]['title'][:80] if it else r.text[:60].replace('\n',' ')))
    except Exception as x: print(n,'ERR',type(x).__name__,str(x)[:80])
