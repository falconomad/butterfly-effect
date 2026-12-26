import re,json
from find import T,F
P=re.compile(r'(?i)(?:revenues?|sales)\b[^.]{0,160}\b(?:attribut|based (?:up)?on|determined|designat|classif|allocat|assign|reflect|report|identif|presented|categor)[^.]{0,160}\b(?:location|locale|headquarter|domicil|ship(?:ped|ment|ping|-to| to)|destination|bill(?:ed|ing|-to| to| from)|origin|country (?:in|of)|countries in|where)\b[^.]*\.?|(?i:based (?:up)?on (?:the )?[^.]{0,60}(?:location|headquarter|domicil|ship|bill|destination|origin)[^.]*)')
K=re.compile(r'(?i)geograph|countr|region|customer|domicil|ship|destination')
out={}
for t in F:
    ls=T.lines(t)
    r=[]
    for i,s in enumerate(ls):
        if len(s)>4000: continue
        for m in P.finditer(s):
            q=m.group(0).strip()
            if K.search(q) and re.search(r'(?i)revenue|sales',s) and not re.search(r'(?i)tax|risk|foreign currency|could|may be adversely|employees',q): r.append((i,q))
    out[t]=r
json.dump(out,open('defs.json','w'))
print(sum(bool(v) for v in out.values()))
