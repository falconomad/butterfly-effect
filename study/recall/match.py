import sys; DATA = sys.argv[1]  # the data folder
import json,sqlite3,re,collections
from datetime import datetime,timedelta
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
W=[w for w in json.load(open('wiki.json')) if w['section'] not in('Sports','Arts and culture','Science and technology')]
c=sqlite3.connect(f'file:{DATA}/engine.db?mode=ro',uri=True)
D=[(s,k,t,p[:10],u,(json.loads(pl).get('language') or 'en') if pl else '') for s,k,t,p,u,pl in c.execute("select source,source_key,title,published_at,url,payload from document where published_at>='2026-12-10' and source not like 'ofac%' and source!='screening_list'")]
print(len(D),collections.Counter(d[5] for d in D).most_common(4))
i=sqlite3.connect(f'file:{DATA}/events_index.db?mode=ro',uri=True)
mem={(s,k):e for s,k,e in i.execute('select source,source_key,event_id from member')}
for s,k,e in i.execute('select source,source_key,event_id from split order by id'): mem[s,k]=e
mg=dict(i.execute('select old_id,event_id from merged'))
def ev(s,k):
    e=mem.get((s,k)); n=0
    while e in mg and n<50: e=mg[e];n+=1
    return e
E=json.load(open(f'{DATA}/site/events.json'))['events']
shown={e['event_id']:e for e in E}
def norm(u): return re.sub(r'^https?://(www\.)?|[?#].*$|/$','',u)
byurl={norm(d[4]):n for n,d in enumerate(D)}
v=TfidfVectorizer(ngram_range=(1,2),sublinear_tf=True,stop_words='english',min_df=1)
X=v.fit_transform([d[2] for d in D]);Q=v.transform([w['text']+' '+' '.join(w['topic'][-1:]) for w in W])
S=(Q@X.T).tocsr();days=np.array([datetime.fromisoformat(d[3]).toordinal() for d in D])
out=[]
for n,w in enumerate(W):
    r=S[n];o=datetime.fromisoformat(w['day']).toordinal()
    c2=[(x,j) for x,j in zip(r.data,r.indices) if -1<=days[j]-o<=2]
    c2.sort(reverse=True)
    url=[byurl[norm(u)] for u in w['urls'] if norm(u) in byurl]
    top=[j for x,j in c2[:60]]
    seen=[];pick=[]
    for j in url+top:
        t=D[j][2][:110]; e=ev(D[j][0],D[j][1])
        if e in seen and len(pick)>2: continue
        if t in [p['t'] for p in pick]: continue
        seen.append(e);pick.append({'t':t,'e':e,'shown':e in shown,'url':j in url,'d':D[j][3][5:]})
        if len(pick)>=6: break
    out.append(w|{'n':n,'cand':pick,'urlhit':bool(url)})
json.dump(out,open('match.json','w'),ensure_ascii=False)
print(len(out),sum(o['urlhit'] for o in out))
