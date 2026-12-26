import lance,csv
d=lance.dataset('hf://datasets/jrmiller/sec-10k/data/filings.lance'); t=d.to_table().to_pandas(); t.to_pickle('/tmp/kl/jr_filings.pkl')
mem={int(m['CIK']):m['Symbol'] for m in csv.DictReader(open('/home/user/kgi-data/impact/members.csv'))}; mem[34088]='XOM'
x=t[t.cik.isin(mem)&(t.date_filed.astype(str)>'2026-09-16')]; print(len(t),len(x)); x=x.assign(t=x.cik.map(mem)); print(x[['t','company','accession','date_filed','period_of_report','num_chunks']].to_string())
