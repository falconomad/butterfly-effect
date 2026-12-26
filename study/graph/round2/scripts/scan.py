import sys; sys.path.insert(0,'/tmp/kl')
from remote import R; import pyarrow.parquet as pq,pyarrow as pa,time,csv,json,pickle,re
from tokenizers import Tokenizer
members={int(r['CIK']) for r in csv.DictReader(open('/home/user/kgi-data/impact/members.csv'))}|{34088}
OUT='/tmp/kl/meta.jsonl'; out=open(OUT,'a'); done={json.loads(l)['file'] for l in open(OUT)}
tot=0
for i in range(92):
    if i in done: continue
    f=R(f'https://huggingface.co/datasets/alea-institute/kl3m-data-edgar-10-k/resolve/main/data/train-{i:05d}-of-00092.parquet')
    p=pq.ParquetFile(f); m=p.metadata; rows=[]
    for g in range(m.num_row_groups):
        st=m.row_group(g).column(6).statistics
        if str(st.max)<'2025-08-01': continue
        t=p.read_row_group(g,columns=['accession','form','filing_date','ciks','sequence','document_type','filename','n_tokens','text_sha256']).to_pylist()
        for k,r in enumerate(t):
            cs=[int(c) for c in r['ciks']]
            if str(r['filing_date'])>='2025-08-01' and set(cs)&members and re.match(r'10-K|EX-13|EX-99',r['document_type']):
                r['filing_date']=str(r['filing_date']); r|={'g':g,'k':k}; rows.append(r)
    out.write(json.dumps({'file':i,'rows':rows})+'\n'); out.flush(); tot+=f.got; print(i,m.num_row_groups,len(rows),f.got>>20,flush=True); time.sleep(1)
print('MB',tot>>20)
