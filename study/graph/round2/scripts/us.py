import sys,re,csv,json; sys.path.insert(0,'/tmp/graph_mining'); from find import T,F,L
import collections
geo=L.read_csv(L.Path('/home/user/kgi-data/graph/inputs/geo.csv.gz')); mem=[r['Symbol'] for r in L.read_csv(L.Path('/home/user/kgi-data/impact/members.csv'))]
us={r['ticker']:r for r in L.read_csv(L.ROOT/'data/us_sales.csv')}
def pr(a): return [f"{a/1e6:,.0f}",f"{a/1e6:,.1f}",f"{a/1e6:,.2f}",f"{a/1e3:,.0f}",f"{a:,.0f}",f"{a/1e9:,.1f}",f"{a/1e9:,.2f}"]
def hit(t,forms,pat=None):
    for i,s in enumerate(T.lines(t)):
        if pat and not re.search(pat,s): continue
        for f in forms:
            if len(f)>3 and re.search(rf'(?<![\d,.]){re.escape(f)}(?![\d,]|\.\d)',s): return i,f,s
    return None
by=collections.defaultdict(list)
for r in geo:
    if r['line_type']=='revenue': by[r['ticker']].append(r)
out={}
for t in mem:
    k=t; rs=by.get(t) or by.get(t.replace('.','-')) or []
    if not rs or t not in F: continue
    y=max(r['period_end'] for r in rs); rs=[r for r in rs if r['period_end']==y]
    u=[r for r in rs if r['iso_codes']=='US' and r['pct']]
    acc=rs[0]['accession']; same=acc==F[t]['accession']
    d=dict(y=y,same=same,n=len(rs),labels=[(r['label'],r['pct'],r['iso_codes']) for r in rs][:14])
    if u:
        r=u[0]; a=float(r['amount']); p=float(r['pct']); tot=a/p*100 if p else 0
        h=hit(t,pr(a),r'(?i)united states|\bU\.?S\.?\b|domestic|america'); h2=hit(t,pr(a)); h3=hit(t,pr(tot) ,r'(?i)total|revenue|sales')
        d|=dict(amount=a,pct=p,tot=tot,hit=h,any=h2,tothit=h3,label=r['label'])
    out[t]=d
json.dump(out,open('/tmp/graph_mining/us.json','w'))
A=[t for t,d in out.items() if 'pct' in d]; ok=[t for t in A if out[t]['hit'] and out[t]['tothit'] and out[t]['same']]
print(len(out),len(A),'ok',len(ok))
print('no us',[t for t,d in out.items() if 'pct' not in d])
print('not in geo',[t for t in mem if t not in out])
for t in A:
    d=out[t]
    if t not in ok: print(t,d['y'],'same' if d['same'] else 'OTHER',d['label'],d['amount']/1e6,d['pct'],'row',d['hit'] and d['hit'][2][:80],'any',d['any'] and d['any'][2][:80],'tot',d['tot']/1e6,d['tothit'] and d['tothit'][2][:60], '| old',us[t]['us_share'])
