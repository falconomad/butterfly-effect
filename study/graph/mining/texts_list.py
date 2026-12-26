# ruff: noqa
import sys,csv; sys.path.insert(0,'/tmp/graph_mining')
from text import latest,G,D,X
L=latest(); cur={r['accession'] for r in X.read_csv(G/'filings_current.csv')}
with open(G/'texts.csv','w',newline='') as h:
    w=csv.writer(h); w.writerow('ticker,cik,filer,accession,acc,form,filed,fiscal_year_end,document,read_at'.split(','))
    for t,v in sorted(L.items()):
        y=int(v['filed'][:4]); u='https://zenodo.org/records/23638441' if v['accession'] in cur else f"https://zenodo.org/records/{X.ZENODO[y]}"
        w.writerow([t,v['cik'],v['filer'],v['accession'],v['acc'],v['form'],v['filed'],v['fiscal_year_end'],v['document'],u])
