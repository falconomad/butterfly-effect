# ruff: noqa
# Rules that proposed sentences to the reader. Kept as they ran; see docs/graph.md.
import sys,re,gzip,json,collections
sys.path.insert(0,'/tmp/graph_mining')
from partners import *
L=latest(); o=json.load(open('/tmp/graph_mining/partners.json')); have={(x['t'],x['h']) for x in o if x['sc']>=3}
add=[]
for t,v in L.items():
    if t in('GOOG','FOX','NWS'): continue
    lines=gzip.decompress((G/'text'/f"{v['acc']}.txt.gz").read_bytes()).decode().split('\n')
    seen=set()
    for i,s in enumerate(lines):
        if len(s)>260 or ' | ' not in s: continue
        m=NAME.search(s.split(' | ')[0]) or SUF.search(s.split(' | ')[0])
        if not m or not re.search(r'\d.*%|\d',s): continue
        h=A.get(m[1],m[1].strip(' ,.'))
        ctx=' '.join(lines[max(0,i-14):i])
        k=re.findall(r'[^.|]*(?:customers?|wholesalers?|distributors?|tenants?)\b[^.|]*(?:sales|revenue|receivable|ABR|rent|NOI)[^.|]*',ctx,re.I)
        if not k or h==t or h in seen or (t,h) in have or norm(h).split(' ')[0]==norm(cons[t]).split(' ')[0]: continue
        seen.add(h); add.append(dict(t=t,h=h,sc=3,k='C',ln=i,s=s,pos=0,acc=v['accession'],filed=v['filed'],samp='',ctx=k[-1].strip()[-220:]))
print(len(add))
drop={'Public Company','PTC'}
o=[x for x in o if x['h'] not in drop and not re.search(r'Bank|Act |Fund|Trust Company|Securities|LLP',x['h'])]+add
grp=collections.OrderedDict()
for x in sorted(o,key=lambda x:(x['t'],x['ln'])): grp.setdefault((x['t'],x['s']),[]).append(x)
out=[];n=0;idx={}
for (t,s),xs in grp.items():
    n+=1; idx[n]=xs
    a=min(x['pos'] for x in xs);b=max(x['pos'] for x in xs)
    w=s if len(s)<=330 else ('…' if a>150 else '')+s[max(0,a-150):min(len(s),max(b+130,a+180))][:480]
    hs=' '.join(x['h'].replace(' ','_')+(('*'+x['samp'][0]) if x['samp'] else '') for x in xs)
    c='{'+xs[0]['ctx'][-130:]+'} ' if xs[0].get('ctx') else ''
    out.append(f"{n} {t}>{hs}: {c}{w}")
json.dump(idx,open('/tmp/graph_mining/idx.json','w'))
open('/tmp/graph_mining/show.txt','w').write('\n'.join(out)); print(n,sum(map(len,out)))
