import json,csv,collections
rows=[r|{'file':d['file']} for d in map(json.loads,open('/tmp/kl/meta.jsonl')) for r in d['rows']]
print(len(rows),collections.Counter(r['filing_date'][:7] for r in rows if r['document_type'].startswith('10-K')))
mem=list(csv.DictReader(open('/home/user/kgi-data/impact/members.csv')))
by=collections.defaultdict(list)
for r in rows:
    if r['document_type'] in('10-K','10-KT','10-K405') and not r['form'].endswith('/A'):
        for c in r['ciks']: by[int(c)].append(r)
miss=[m['Symbol'] for m in mem if int(m['CIK']) not in by]
print(len(miss),miss)
import pickle; pickle.dump((rows,dict(by)),open('/tmp/kl/pick.pkl','wb'))
new={m['Symbol']:max(by[int(m['CIK'])],key=lambda r:r['filing_date']) for m in mem if int(m['CIK']) in by}
old=[t for t,r in new.items() if r['filing_date']<'2025-12-27']; print(len(old),old)
print(sum(r['n_tokens'] for r in new.values())/1e6, len({(r['file'],r['g']) for r in new.values()}))
print(sorted((r['n_tokens'],t) for t,r in new.items())[:25])
