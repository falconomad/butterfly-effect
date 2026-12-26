import sys,re,csv,json,gzip,collections; sys.path.insert(0,'/tmp/graph_mining'); from find import T,F
rows=[r for r in csv.DictReader(gzip.open('/home/user/kgi-data/graph/inputs/geo.csv.gz','rt')) if r['line_type']=='revenue']
last={}
for r in rows: last[r['ticker']]=max(last.get(r['ticker'],''),r['period_end'])
def pr(a): return [f"{a/1e6:,.0f}",f"{a/1e6:,.1f}",f"{a/1e6:,.2f}",f"{a/1e3:,.0f}",f"{a/1e9:,.1f}",f"{a/1e9:,.2f}"]
ok=[];no=[]
seen=set()
for r in rows:
    t=r['ticker'].replace('-','.')
    if r['period_end']!=last[r['ticker']] or t not in F or not r['pct']: continue
    iso=r['iso_codes']; c=None
    if re.fullmatch('[A-Z]{2}',iso) and iso!='US': c=iso
    elif iso in('CN HK','HK CN'): c='CN'
    elif iso in('CN HK TW','CN TW HK','CN HK MO','CN HK MO TW'): c='CN*'
    if not c or (t,c) in seen: continue
    seen.add((t,c))
    same=r['accession']==F[t]['accession']; a=float(r['amount']); h=None
    if same:
        for i,s in enumerate(T.lines(t)):
            for f in pr(a):
                if len(f)>2 and re.search(rf'(?<![\d,.]){re.escape(f)}(?![\d,]|\.\d)',s) and re.search(re.escape(r['label'].split(' ')[0].split('(')[0][:6]),s,re.I): h=(i,s); break
            if h: break
    (ok if h or not same else no).append((t,c,float(r['pct'])/100,r['label'],r['period_end'],r['accession'],a/1e6,same,h[1][:260] if h else None))
json.dump((ok,no),open('/tmp/graph_mining/geoc.json','w'))
print(len(ok),len(no),len({x[0] for x in ok})); print(collections.Counter(x[1] for x in ok).most_common(40))
for x in no: print('NO',x[:7])
print([ (x[0],x[2],x[3],(x[8] or '')[:60]) for x in ok if x[1]=='CN*'])
print(collections.Counter(r['iso_codes'] for r in rows if ' ' in r['iso_codes'] and len(r['iso_codes'])<14).most_common(30))
