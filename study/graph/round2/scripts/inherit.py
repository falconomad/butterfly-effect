import sys,json,re,csv,gzip,difflib,collections; sys.path.insert(0,'/home/user/butterfly-effect/src')
from globalintel import graph_links as L
S=L.STUDY; old=collections.defaultdict(list)
V={'partner':L.verdicts(S/'partner_accepts.txt'),'commodity':L.verdicts(S/'commodity_verdicts.txt'),'plant':L.verdicts(S/'plant_accepts.txt')}
for r in csv.DictReader(gzip.open(S/'candidates.csv.gz','rt',encoding='utf-8')): old[r['list'],r['ticker']].append(r)
nz=lambda s:re.sub(r'[\d.,%$|]+','#',re.sub(r'[“”"’\'‘]','',s)).lower().strip()
P=lambda f:json.load(open('/tmp/graph_mining/'+f))
cand=[]
for n,xs in P('idx.json').items(): cand.append(dict(list='partner',n=int(n),t=xs[0]['t'],s=xs[0]['s'],ln=xs[0]['ln'],labels=[[x['h'],x['pos']] for x in xs],head=bool(xs[0].get('ctx')),ctx=xs[0].get('ctx','')))
for n,x in P('cidx.json').items(): cand.append(dict(list='commodity',n=int(n),t=x['t'],s=x['s'],ln=x['ln'],labels=x['ks'],head=False,ctx=''))
for n,x in P('pidx.json').items(): cand.append(dict(list='plant',n=int(n),t=x['t'],s=x['s'],ln=x['ln'],labels=x['ks'],head=False,ctx='',ins=x['ins']))
c=collections.Counter()
for x in cand:
    best=(0,None)
    for r in old[x['list'],x['t']]:
        a,b=nz(x['s']),nz(r['text'])
        q=1 if a==b else (difflib.SequenceMatcher(None,a,b,autojunk=False).ratio() if abs(len(a)-len(b))<0.25*max(len(a),len(b)) else 0)
        if q>best[0]: best=(q,r)
    q,r=best; lab=lambda l:{(y[0] if isinstance(y,list) else y) for y in l}
    if q>=.93 and lab(x['labels'])<=lab(json.loads(r['labels'])):
        x['inherit']=V[x['list']].get(int(r['n']),None if x['list']!='commodity' else '-'); x['from']=int(r['n']); x['q']=q; c[x['list'],'inherit' if q==1 else 'inherit~',x['inherit'] is not None]+=1
    else: c[x['list'],'read']+=1
    if q>=.6: x['near']=(int(r['n']),round(q,2),V[x['list']].get(int(r['n'])))
json.dump(cand,open('/tmp/graph_mining/cand.json','w')); print(c)
