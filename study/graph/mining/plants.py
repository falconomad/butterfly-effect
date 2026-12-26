# ruff: noqa
# Rules that proposed sentences to the reader. Kept as they ran; see docs/graph.md.
import sys,re,gzip,json,collections
sys.path.insert(0,'/tmp/graph_mining')
from partners import *
from concurrent.futures import ProcessPoolExecutor
CC={'CN':r"China(?! mainland Hong)|\bPRC\b",'TW':'Taiwan','MX':'Mexico(?! City)|Ciudad Juarez|Tijuana','CA':'Canada|Ontario|Quebec|Alberta','JP':'Japan','DE':'Germany','GB':r'United Kingdom|\bU\.K\.|\bUK\b|England|Scotland|Wales\b','IE':r'(?<!Northern )Ireland','FR':'France','IT':'Italy','ES':'Spain','NL':'Netherlands','BE':'Belgium','CH':'Switzerland','AT':'Austria','SE':'Sweden','DK':'Denmark','FI':'Finland','NO':'Norway','PL':'Poland','CZ':'Czech Republic|Czechia','HU':'Hungary','RO':'Romania','PT':'Portugal','TR':'Turkey|Türkiye','RU':'Russia','UA':'Ukraine','IL':'Israel','SA':'Saudi Arabia','AE':r'United Arab Emirates|\bUAE\b|Dubai','QA':'Qatar','KW':'Kuwait','EG':'Egypt','IQ':'Iraq|Kurdistan','OM':r'\bOman\b','IN':r'\bIndia\b','PK':'Pakistan','BD':'Bangladesh','LK':'Sri Lanka','VN':'Vietnam','TH':'Thailand','MY':'Malaysia','SG':'Singapore','ID':'Indonesia','PH':'Philippines','KH':'Cambodia','KR':r'South Korea|(?<!North )\bKorea\b','AU':'Australia','NZ':'New Zealand','BR':'Brazil','AR':'Argentina','CL':r'\bChile\b','PE':r'\bPeru\b','CO':r'\bColombia\b','CR':'Costa Rica','DO':'Dominican Republic','ZA':'South Africa','NG':'Nigeria','KZ':'Kazakhstan','GH':'Ghana','SR':'Suriname','GY':'Guyana','TT':'Trinidad','PR':'Puerto Rico','HN':'Honduras','SK':'Slovakia','SI':'Slovenia','BG':'Bulgaria','RS':'Serbia','LT':'Lithuania','EE':'Estonia','MA':'Morocco','TN':'Tunisia'}
RX={k:re.compile(v) for k,v in CC.items()}
MF=re.compile(r"manufactur|\bplants?\b|factor(?:y|ies)|\bmills?\b|smelter|refiner(?:y|ies)|\bmines?\b|mining|wafer fab|fabrication|assembl|production facilit|foundr|produced in|brewer(?:y|ies)|distiller(?:y|ies)|processing facilit|packaging facilit|test facilit|test operations|contract manufactur",re.I)
NO=re.compile(r"treaty|tax rate|tax holiday|statutory|competit|Exhibit|lawsuit|pension|deferred|inspection|tariffs? on|conflict between|conflict in|war in|sanction|invasion|customers|sales to|net sales in|revenue|closed|closure|sold our|divest|earthquake|former",re.I)
def job(a):
    t,acc=a; ls=gzip.decompress((G/'text'/f'{acc}.txt.gz').read_bytes()).decode().split('\n')
    # item 2 span: last 'Item 2. Properties' heading followed by >300 chars
    st=[i for i,s in enumerate(ls) if re.match(r'(?i)^(part i\W+)?item\s*2\W*\s*(description of )?propert',s) and len(s)<120] or [i for i,s in enumerate(ls) if re.match(r'(?i)^properties$',s)]
    span=(0,0)
    for i in st:
        j=next((k for k in range(i+1,min(len(ls),i+400)) if re.match(r'(?i)^item\s*3\W|^legal proceedings$',ls[k])),min(len(ls),i+120))
        if j-i>span[1]-span[0]: span=(i,j)
    best={}
    for ln,s in sentences('\n'.join(ls)):
        ins=span[0]<ln<span[1]
        if len(s)>1500: continue
        if not MF.search(s): continue
        if not ins and (NO.search(s) or ' | ' in s): continue
        if ins and re.search('former|closed',s): continue
        g=[k for k,r in RX.items() if r.search(s)]
        if not g: continue
        sc=3*ins+2*bool(re.search(r'manufactur\w*|plant|factor|refiner|\bmine|mill|fab',s,re.I))+2*bool(re.search(r'(manufactur\w+|plants?|facilit\w+|produc\w+|factories|mines?|refiner\w+|assembl\w+).{0,80}(located|locations|\bin\b)|located in|(own|operate|lease)',s,re.I))+min(3,len(g)*.5)+bool(re.search(r'\b(our|we|the company)\b',s,re.I))-(len(s)>700)
        for k in g:
            if k not in best or sc>best[k][0]: best[k]=(sc,ln,s,ins)
    # headed list rows in item 2
    head=''
    for i in range(*span):
        s=ls[i]
        if re.search(r'manufactur|plant|production|mill|refiner|mine',s,re.I) and len(s)<200: head=(i,s)
        if ' | ' in s or len(s)<160:
            for k,r in RX.items():
                if r.search(s) and k not in best and head and i-head[0]<40 and not re.search('headquarter|office|warehouse|distribution cent',s,re.I): best[k]=(0.5,i,head[1]+' ⟂ '+s if head[0]!=i else s,True)
    return t,best,span
if __name__=='__main__':
    L=latest(); it=[(t,v['acc']) for t,v in sorted(L.items()) if t not in('GOOG','FOX','NWS')]
    out=[];idx={};n=0;links=0
    with ProcessPoolExecutor(3) as p:
        for t,b,sp in p.map(job,it,chunksize=8):
            g=collections.OrderedDict()
            for k,(sc,ln,s,ins) in sorted(b.items(),key=lambda x:(-x[1][0],x[1][1])): g.setdefault((s,ln,ins,sc),[]).append(k)
            m=0
            for (s,ln,ins,sc),ks in g.items():
                if sc<4 and sc!=0.5: continue
                m+=1
                if m>7: break
                n+=1; idx[n]=dict(t=t,ks=ks,ln=ln,s=s,ins=ins); links+=len(ks)
                a=max(0,min(RX[k].search(s).start() for k in ks)-170)
                out.append(f"{n} {t}{'²' if ins else ''} [{' '.join(ks)}] {('…' if a else '')+s[a:a+300]}")
    json.dump(idx,open('/tmp/graph_mining/pidx.json','w')); open('/tmp/graph_mining/plants.txt','w').write('\n'.join(out)); print(n,links,sum(map(len,out)),len({v['t'] for v in idx.values()}))
