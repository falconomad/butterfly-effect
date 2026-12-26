import json,csv,gzip,re,sys; sys.path.insert(0,'/home/user/butterfly-effect/src'); from pathlib import Path
from globalintel import graph_links as L
O=L.STUDY/'round2'; O.mkdir(exist_ok=True); R=Path('/tmp/graph_mining/r2'); c=json.load(open('/tmp/graph_mining/cand.json'))
def rd(f): return {int(re.match(r'\d+',l)[0]):re.match(r'\d+(.*)',l)[1].rstrip() for l in open(f) if re.match(r'\d',l)}
read={k:rd(R/f'{k}_read.txt') for k in('partner','commodity','plant')}
old={'partner':'partner_accepts.txt','commodity':'commodity_verdicts.txt','plant':'plant_accepts.txt'}
with gzip.open(O/'candidates.csv.gz','wt',encoding='utf-8',newline='') as h:
    w=csv.writer(h); w.writerow('list,n,ticker,line,labels,text,heading,same_as_before'.split(','))
    for x in c: w.writerow([x['list'],x['n'],x['t'],x['ln'],json.dumps(x['labels'],ensure_ascii=False),x['s'],x['ctx'] if x['head'] else '',x.get('from','') if 'inherit' in x else ''])
oldl={k:rd(L.STUDY/v) for k,v in old.items()}
for k,f in old.items():
    out=[]
    for x in c:
        if x['list']!=k: continue
        if 'inherit' in x:
            v=oldl[k].get(x['from']); 
            if k=='commodity' and (v or '').strip()=='-': v=None
        else: v=read[k].get(x['n'])
        if v is not None: out.append(f"{x['n']}{v}")
        elif k=='commodity': out.append(f"{x['n']} -")
    bad=set(read[k])-{x['n'] for x in c if x['list']==k and 'inherit' not in x}; print(k,len(out),'unmatched',bad)
    (O/f).write_text('\n'.join(out)+'\n')
