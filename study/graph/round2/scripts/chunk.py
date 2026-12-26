import lance,pandas as pd,csv,pickle,time
t=pd.read_pickle('/tmp/kl/jr_filings.pkl')
print(t[t.company.str.contains('EXXON|Versant|VYLR|Honeywell Aero|HONEYWELL',case=False)&(t.fiscal_year>=2024)][['cik','company','accession','date_filed','period_of_report']].to_string())
mem={int(m['CIK']):m['Symbol'] for m in csv.DictReader(open('/home/user/kgi-data/impact/members.csv'))}
x=t[t.cik.isin(mem)&(t.date_filed.astype(str)>'2026-09-16')]
acc=['0001327567-26-000023']
d=lance.dataset('hf://datasets/jrmiller/sec-10k/data/chunks.lance')
s=time.time(); o=d.to_table(columns=['accession','section','chunk_index','text'],filter="accession in (%s)"%','.join(f"'{a}'" for a in acc),with_row_id=True)
print(o.num_rows,time.time()-s); o.to_pandas().to_pickle('/tmp/kl/jr_chunks2.pkl')
