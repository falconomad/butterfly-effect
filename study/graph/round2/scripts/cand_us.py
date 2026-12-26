import re,json,csv
from find import T,F
o=json.load(open('us.json'))
US=re.compile(r"^(?:Total |Net sales.{0,6}in the |Revenues?.{0,6}in the )?(?:(?:The |In the )?United States|U\.?\s?S\.?|Domestic|North America|Americas|Total Domestic|Total U\.S)\b[^|]{0,45}\|",re.I)
SE=re.compile(r"(?:\b\d{1,3}(?:\.\d+)?\s?%|substantially all|predominantly|all of (?:our|the Company)|majority|primarily|entirely|two-thirds|approximately half|no material|not material|immaterial|insignificant|less than)",re.I)
S2=re.compile(r"(?:revenues?|net sales|sales|premiums|rental|customers|operations|properties|business)",re.I)
S3=re.compile(r"(?:United States|\bU\.S\.|domestic|foreign countries|international|outside North America|non-U\.S)",re.I)
BAD=re.compile(r"(?i)tax|currency|treasury|GAAP|interest rate|securit(?:y|ies)|pension|dollar|goodwill|employees|patent|credit loss|Postal")
out={}
for t in F:
    d=o.get(t)
    if d and d.get('hit') and d.get('tothit') and d['same'] and US.match(d['hit'][2]): continue
    a=[];b=[]
    for i,s in enumerate(T.lines(t)):
        if US.match(s) and len(re.findall(r'\d[\d,.]*',s))>=2 and not re.search(r'(?i)treasury|government|federal|statutory|corporate \||agenc|equit|fixed inc|securit',s): a.append((i,s[:150]))
        elif '|' not in s:
            for q in re.split(r'(?<=[a-z\)%]\.)\s+(?=[A-Z])',s):
                if len(q)<600 and SE.search(q) and S2.search(q) and S3.search(q) and not BAD.search(q): b.append((i,q[:420]))
    out[t]=(a,b)
json.dump(out,open('cand_us.json','w')); print(len(out)); print(' '.join(out))
