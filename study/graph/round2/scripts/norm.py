import pickle,gzip,re,csv,pandas as pd,collections
from pathlib import Path
G=Path('/home/user/kgi-data/graph'); RAW=G/'hf'; OUT=G/'text_new'; OUT.mkdir(exist_ok=True)
new,want=pickle.load(open('/tmp/kl/new.pkl','rb')); jf=pd.read_pickle('/tmp/kl/jr_filings.pkl').drop_duplicates('accession').set_index('accession'); jc=pd.read_pickle('/tmp/kl/jr_chunks.pkl')
mem=list(csv.DictReader(open('/home/user/kgi-data/impact/members.csv')))
def md(t):
    out=[]
    for s in t.split('\n'):
        s=s.strip()
        if s.startswith('|'):
            if re.fullmatch(r'[|\s:-]+',s): continue
            s=re.sub(r'\\([|*_#$~\[\]])',r'\1',s)
        s=re.sub(r'^#{1,6}\s+','',s); s=s.replace('**','')
        s=re.sub(r'(\s*\|\s*)+',' | ',s).strip(' |'); s=re.sub(r'\s+',' ',s)
        if s: out.append(s)
    return '\n'.join(out)
def join(ts):
    o=ts[0]
    for t in ts[1:]:
        k=next((n for n in range(min(260,len(t),len(o)),14,-1) if o.endswith(t[:n])),0)
        if not k:   # overlap may be separated by a different blank
            o+='\n'+t
        else: o+=t[k:]
    return o
docs=collections.defaultdict(list)
for r in want: docs[r['accession']].append(r)
KL='https://huggingface.co/datasets/alea-institute/kl3m-data-edgar-10-k'; JR='https://huggingface.co/datasets/jrmiller/sec-10k'
late={int(r.cik):a for a,r in jf.loc[list(dict.fromkeys(jc.accession))].iterrows()}
rows=[];ms=[]
for m in mem:
    t=m['Symbol'];c=34088 if t=='XOM' else int(m['CIK'])
    if c in late and jf.loc[late[c],'date_filed'].year==2026 and jf.loc[late[c],'date_filed'].isoformat()>(new[t]['filing_date'] if t in new else ''):
        a=late[c]; x=jc[jc.accession==a]; txt='\n'.join(join(list(g.sort_values('chunk_index').text)) for _,g in x.groupby('section',sort=False)); url=JR; f=str(jf.loc[a,'date_filed']); form='10-K'
    elif t in new:
        r=new[t]; a=r['accession']; txt='\n'.join(gzip.decompress((RAW/f"{a}_{d['sequence']}.md.gz").read_bytes()).decode() for d in sorted(docs[a],key=lambda d:d['sequence'])); url=KL; f=r['filing_date']; form=r['form']
    else: ms.append(t); continue
    txt=md(txt); acc=a.replace('-',''); (OUT/f'{acc}.txt.gz').write_bytes(gzip.compress(txt.encode(),5))
    j=jf.loc[a] if a in jf.index else None
    fy=str(j.period_of_report)[:10] if j is not None else ''
    if not fy:
        q=re.search(r'(?i)(?:fiscal|transition)?\s*(?:year|period) ended:?\s*\|?\s*([A-Z][a-z]+ \d{1,2}, ?\d{4})',txt); fy=str(pd.to_datetime(q[1]).date()) if q else ''; print('fy',t,fy)
    fy='2025-12-31' if t=='FERG' else fy; rows.append([t,c,(j.company if j is not None else m['Security']),a,acc,form,f,fy,'',url,len(txt)])
with open(G/'texts_new.csv','w',newline='') as h:
    w=csv.writer(h); w.writerow('ticker,cik,filer,accession,acc,form,filed,fiscal_year_end,document,read_at'.split(',')); w.writerows(r[:-1] for r in rows)
print(len(rows),'missing',ms); print(sorted((r[-1],r[0]) for r in rows)[:15]); print(collections.Counter(r[7][:7] for r in rows)); print([r[0:1]+[r[6]] for r in rows if r[6]<'2025-12-27'])
print([(d['accession'],d['document_type'],d['n_tokens']) for v in docs.values() for d in v if d['document_type'].startswith('EX')])
