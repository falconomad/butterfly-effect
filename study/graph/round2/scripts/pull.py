import sys; sys.path.insert(0,'/tmp/kl')
from remote import R; import pyarrow.parquet as pq,pickle,csv,collections,gzip,hashlib,time
from pathlib import Path; import json
rows,by=pickle.load(open('/tmp/kl/pick.pkl','rb')); J=json.load(open('/tmp/kl/tokenizer.json'))
def b2u():
    bs=list(range(33,127))+list(range(161,173))+list(range(174,256)); cs=bs[:]; n=0
    for b in range(256):
        if b not in bs: bs.append(b); cs.append(256+n); n+=1
    return {chr(c):b for b,c in zip(bs,cs)}
U=b2u(); V={i:bytes(U[c] for c in s) for s,i in J['model']['vocab'].items() if all(c in U for c in s)}
for a in J['added_tokens']: V[a['id']]=a['content'].encode()
RAW=Path('/home/user/kgi-data/graph/hf'); 
mem={m['Symbol']:int(m['CIK']) for m in csv.DictReader(open('/home/user/kgi-data/impact/members.csv'))}; mem['XOM']=34088
new={t:max(by[c],key=lambda r:r['filing_date']) for t,c in mem.items() if c in by}
print(len(new)); acc={r['accession'] for r in new.values()}
want=[r for r in rows if r['accession'] in acc and r['document_type'].startswith(('10-K','EX-13'))]
want=list({(r['accession'],r['sequence']):r for r in want}.values()); print(len(want),collections.Counter(r['document_type'] for r in want))
pickle.dump((new,want),open('/tmp/kl/new.pkl','wb'))
g=collections.defaultdict(list)
for r in want: g[r['file'],r['g']].append(r)
bad=0;f=None;cur=-1
for (i,k),rs in sorted(g.items()):
    todo=[r for r in rs if not (RAW/f"{r['accession']}_{r['sequence']}.md.gz").exists()]
    if not todo: continue
    if i!=cur:
        f=R(f'https://huggingface.co/datasets/alea-institute/kl3m-data-edgar-10-k/resolve/main/data/train-{i:05d}-of-00092.parquet'); p=pq.ParquetFile(f); cur=i
    col=p.read_row_group(k,columns=['tokens']).column(0)
    for r in todo:
        t=b''.join(V[x] for x in col[r['k']].as_py()).decode('utf-8','replace')
        ok=hashlib.sha256(t.encode()).hexdigest()==r['text_sha256']; bad+=not ok
        (RAW/f"{r['accession']}_{r['sequence']}.md.gz").write_bytes(gzip.compress(t.encode(),5))
    print(i,k,len(todo),bad,flush=True)
