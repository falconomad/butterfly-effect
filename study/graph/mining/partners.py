# ruff: noqa
# Rules that proposed sentences to the reader. Kept as they ran; see docs/graph.md.
import sys,gzip,re,csv,json,collections
from pathlib import Path
sys.path.insert(0,'/tmp/graph_mining'); sys.path.insert(0,'/home/user/butterfly-effect/src')
from text import latest,G,D,X
A={}  # alias regex text -> canonical id
def add(cid,*names):
    for n in names: A[n]=cid
cons={r['Symbol']:r['Security'] for r in X.read_csv(D/'inputs/constituents.csv')}
SKIP={'GOOG','FOX','NWS','ALL','A','T','P','V','MA','L','GEN','NOW','PPL','TPL','ICE','SO','O','Q','D','F','HON','HONA','VYLR','VMRK','SKYD','DOW','TGT','BALL','BLK','MS','GS','JPM','C','BAC','WFC','USB','PNC','TFC','BNY','STT','NTRS','CFG','FITB','HBAN','KEY','RF','MTB','COF','SCHW','RJF','MCO','SPGI','NDAQ','MSCI','CME','CBOE','AON','WTW','MRSH','AJG','BRO','BX','KKR','APO','ARES','IVZ','BEN','TROW','AMP','PFG','EFX','CRL','IT','FDXF','EXPE','ROP'}
for t,n in cons.items():
    if t in SKIP: continue
    n=re.sub(r'\(.*?\)','',n); n=re.sub(r',? (Inc\.?|Corp\.?|Corporation|plc|Ltd\.?|& Co\.|Company|Companies|Holdings|Group)$','',n.strip()).strip(' ,')
    n=re.sub(r',? (Inc\.?|Corp\.?|Corporation|Company|Companies|Holdings|Group)$','',n).strip(' ,')
    if len(n)>=3: add(t,n)
add('AMZN','Amazon','AWS','Amazon Web Services');add('GOOGL','Google','Alphabet');add('META','Facebook','Meta Platforms');add('T','AT&T');add('VZ','Verizon');add('MSFT','Microsoft')
add('F','Ford Motor','Ford');add('GM','General Motors','GM');add('HON','Honeywell');add('TGT','Target Corporation','Target');add('DOW','Dow Chemical','Dow Inc');add('COR','AmerisourceBergen','Cencora')
add('MCK','McKesson');add('CAH','Cardinal Health','Cardinal');add('CVS','CVS','Caremark');add('CI','Express Scripts','Cigna','Evernorth');add('UNH','OptumRx','UnitedHealth','Optum');add('WMT','Walmart','Wal-Mart',"Sam's Club")
add('RTX','Raytheon','Pratt & Whitney','Collins Aerospace');add('GE','GE Aerospace','General Electric');add('SPGI','S&P Dow Jones');add('LLY','Eli Lilly','Lilly');add('PFE','Pfizer');add('DIS','Disney','ESPN','Walt Disney')
add('BRK.B','BNSF','Berkshire Hathaway');add('HD','Home Depot');add('LOW',"Lowe's","Lowe’s");add('KR','Kroger');add('COST','Costco');add('BALL','Ball Corporation');add('SPG','Simon Property');add('DD','DuPont')
add('PM','Philip Morris International','PMI');add('CMCSA','Comcast','NBCUniversal');add('SKYD','Paramount');add('KDP','Keurig Dr Pepper');add('KO','Coca-Cola');add('SLB','Schlumberger','SLB');add('MRK','Merck');add('JNJ','Johnson & Johnson','Janssen')
add('DE','Deere','John Deere');add('CAT','Caterpillar');add('BBY','Best Buy');add('DXCM','Dexcom','DexCom');add('MCD',"McDonald’s","McDonald's");add('LIN','Linde','Praxair');add('SMCI','Super Micro','Supermicro')
F={'TSMC':['TSMC','Taiwan Semiconductor'],'Samsung':['Samsung'],'Foxconn (Hon Hai)':['Foxconn','Hon Hai'],'Pegatron':['Pegatron'],'Wistron':['Wistron'],'Quanta Computer':['Quanta Computer'],'UMC':['UMC','United Microelectronics'],'GlobalFoundries':['GlobalFoundries','GLOBALFOUNDRIES'],'ASE':['ASE','Advanced Semiconductor Engineering','Siliconware','SPIL'],'Amkor':['Amkor'],'SMIC':['SMIC','Semiconductor Manufacturing International'],'SK hynix':['SK hynix','SK Hynix','Hynix'],'Kioxia':['Kioxia'],'Panasonic':['Panasonic'],'LG Energy Solution':['LG Energy','LGES'],'LG':['LG Electronics','LG Display','LG Chem'],'CATL':['CATL','Contemporary Amperex'],'ASML':['ASML'],'Carl Zeiss':['Zeiss'],'Tokyo Electron':['Tokyo Electron'],'Huawei':['Huawei'],'Xiaomi':['Xiaomi'],'Airbus':['Airbus'],'Bombardier':['Bombardier'],'Rolls-Royce':['Rolls-Royce'],'Safran':['Safran'],'CFM International':['CFM International','CFM'],'Spirit AeroSystems':['Spirit AeroSystems'],'Embraer':['Embraer'],'Toyota':['Toyota'],'Honda':['Honda'],'Volkswagen':['Volkswagen','VW'],'Stellantis':['Stellantis'],'BMW':['BMW'],'Mercedes-Benz':['Mercedes','Daimler'],'Hyundai':['Hyundai'],'Nissan':['Nissan'],'Volvo':['Volvo'],'BYD':['BYD'],'Sony':['Sony'],'Nintendo':['Nintendo'],'Lenovo':['Lenovo'],'Flex':[],'Celestica':['Celestica'],'Sanmina':['Sanmina'],'Fabrinet':['Fabrinet'],'Benchmark':['Benchmark Electronics'],'Plexus':['Plexus'],'Walgreens':['Walgreens'],'Rite Aid':['Rite Aid'],'Albertsons':['Albertsons'],'Novo Nordisk':['Novo Nordisk'],'Novartis':['Novartis','Sandoz'],'Roche':['Roche','Genentech'],'Sanofi':['Sanofi'],'Bayer':['Bayer'],'AstraZeneca':['AstraZeneca'],'GSK':['GSK','GlaxoSmithKline'],'Lonza':['Lonza'],'Catalent':['Catalent'],'Samsung Biologics':['Samsung Biologics'],'Takeda':['Takeda'],'BioNTech':['BioNTech'],'Ericsson':['Ericsson'],'Nokia':['Nokia'],'Arrow Electronics':['Arrow Electronics'],'Avnet':['Avnet'],'Ingram Micro':['Ingram Micro'],'TD Synnex':['TD Synnex','TD SYNNEX','Synnex','Tech Data'],'WT Microelectronics':['WT Microelectronics'],'Siemens':['Siemens'],'Mitsubishi':['Mitsubishi'],'Hitachi':['Hitachi'],'Toshiba':['Toshiba'],'Canon':['Canon'],'Shell':['Shell'],'BP':['BP'],'TotalEnergies':['TotalEnergies'],'Saudi Aramco':['Aramco'],'QatarEnergy':['QatarEnergy','Qatar Petroleum'],'BASF':['BASF'],'Nutrien':['Nutrien'],'Cargill':['Cargill'],'Nestlé':['Nestl'],'Unilever':['Unilever'],'AB InBev':['AB InBev','Anheuser'],'OpenAI':['OpenAI'],'Anthropic':['Anthropic'],'CoreWeave':['CoreWeave'],'Westinghouse':['Westinghouse'],'Orano':['Orano'],'Rosatom/TENEX':['Tenex','TENEX','Rosatom'],'Vestas':['Vestas'],'BAE Systems':['BAE'],'Synopsys':[]}
for k,v in F.items(): add(k,*v)
gov={'US government':r"(?:U\.? ?S\.?|United States) (?:[Ff]ederal )?[Gg]overnment|Department of Defense|\bDoD\b|U\.S\. Navy|U\.S\. Army|U\.S\. Air Force|\bCMS\b|Medicare"}
names=sorted(A,key=len,reverse=True)
NAME=re.compile(r'(?<![\w&-])('+'|'.join(re.escape(n) for n in names)+r')(?![\w-])')
SUF=re.compile(r"\b((?:[A-Z][\w&’'\.-]*,? ){1,5}(?:Inc\.?|Corp\.?|Corporation|Ltd\.?|Limited|LLC|L\.P\.|LP|plc|PLC|AG|N\.V\.|GmbH|S\.A\.|S\.p\.A\.|A/S|K\.K\.|Company|Co\.))(?![\w])")
CUST=re.compile(r"(accounted for|represent|compris|constitut|deriv|approximately|more than|greater than|exceed|or more|10%|over).{0,200}(%|percent).{0,200}(sales|revenue|receivable|customer)|(%|percent) of .{0,80}(sales|revenue|receivable)|(largest|significant|major|principal|key|primary) (customer|client|tenant|distributor|wholesaler|reseller)|customers? (include|including|such as|like|are)|sales to|sold to|suppl(?:y|ies) .{0,60} to |wholesaler|tenants|wholesale distributor|accounted for (substantially|a significant|a majority|the majority)|collaborat|partner|licens|agreement with|(on|through) .{0,30}marketplace",re.I)
SUPP=re.compile(r"supplier|supplied by|supply agreement|supply contract|manufactured (?:by|for us)|manufactures? .{0,80}for us|foundr|contract manufactur|outsourc|purchase.{0,100} from|sole[- ]source|single[- ]source|rel(?:y|ies) (?:up)?on|depend(?:s|ent)? (?:up)?on|third[- ]party manufactur|assembled by|procure|obtain.{0,60}from|exclusive|franchis|bottler|provided by",re.I)
BAD=re.compile(r"competit|compete|lawsuit|plaintiff|\bcourt\b|litigation|filed a|credit agreement|administrative agent|indenture|trustee|underwriter|served as|director of|vice president|prior to joining|Exhibit|incorporated (?:herein )?by reference|he was|she was|patent infringement|acquired all|complaint|has been with|Registrant|joined ",re.I)
SENT=re.compile(r'(?<=[a-z\)%0-9”"][\.\?!;])\s+(?=[A-Z“"])')
def sentences(txt):
    for ln,line in enumerate(txt.split('\n')):
        if len(line)<25: continue
        for s in SENT.split(line) if len(line)>300 else [line]: yield ln,s.strip()
def norm(n): return re.sub(r"[^a-z0-9]+",' ',re.sub(r",? (Inc\.?|Corp\.?|Corporation|Ltd\.?|Limited|LLC|L\.P\.|plc|Company|Co\.|Holdings|Group|N\.V\.|AG)\b\.?",'',n).lower()).strip()
def known(h,extra): return h in cons or h in F or h in gov or h in extra
def mine(a):
    t,v,sm=a; out=[]
    if 1:
        txt=gzip.decompress((G/'text'/f"{v['acc']}.txt.gz").read_bytes()).decode()
        me=norm(cons[t]).split(' ')[0]
        best={}
        extra={}
        for n in sm:
            c=re.sub(r",? (Inc\.?|Corp\.?|Corporation|Ltd\.?|Limited|LLC|L\.P\.|plc|Company|Co\.)(?![\w]).*$",'',n).strip(' ,.')
            if len(c)>3 and c[0].isupper() and not re.search(r'(?i)^(customers?|government|u\.?s\.?|the|medicare|medicaid|institution|various|third|federal)',c): extra[c]=n
        ex=re.compile(r'(?<![\w&-])('+'|'.join(re.escape(n) for n in sorted(extra,key=len,reverse=True))+r')(?![\w-])') if extra else None
        for ln,s in sentences(txt):
            if len(s)>1600: continue
            c,p=CUST.search(s),SUPP.search(s)
            known_any=NAME.search(s)
            if not(c or p): continue
            bad=bool(BAD.search(s)); hits={}
            for m in NAME.finditer(s): hits.setdefault(A[m[1]],m)
            for g,rx in gov.items():
                m=re.search(rx,s)
                if m and re.search(r'%|percent',s) and re.search('sales|revenue',s): hits.setdefault(g,m)
            for m in SUF.finditer(s):
                if not NAME.search(m[1]) : hits.setdefault(m[1].strip(' ,.'),m)
            if ex:
                for m in ex.finditer(s):
                    if not NAME.search(m[1]): hits.setdefault(m[1],m)
            for h,m in hits.items():
                if h==t or norm(h).split(' ')[0]==me or (bad and not known(h,extra)) or re.match(r'(?i)(the|our|parent|u\.s\. the|this|each|such|a|an|investment|holding|see|note)\b',h): continue
                pct=bool(re.search(r'\d ?%|percent',s)); kn=known(h,extra)
                sc=3*bool(c and pct)+2*bool(re.search(r'largest|significant customer|major customer|sole|single|supplier|foundr|contract manufactur|depend|rel(y|ies) ',s,re.I))+2*kn-(len(s)>700)-2*bad-1*(' | ' in s and len(s)>300)
                if h not in best or sc>best[h][0]: best[h]=(sc,ln,s,m.start(),'C' if c and not(p and not pct) else 'S')
        for h,(sc,ln,s,pos,k) in best.items():
            if sc<2 and not (sc>=1 and h in extra): continue
            inS=[r for n,r in sm.items() if h==n or norm(h) and norm(h)==norm(n) or h in cons and r['related_ticker'].replace('-','.')==h or extra.get(h)==n or h in F and any(a.lower() in n.lower() for a in F[h])]
            out.append(dict(t=t,h=h,sc=sc,k=k,ln=ln,s=s,pos=pos,acc=v['accession'],filed=v['filed'],samp=(inS[0]['relation_type'][:1]+inS[0]['filing_accession']) if inS else ''))
    return out
if __name__=='__main__':
    L=latest(); samp=collections.defaultdict(dict)
    for r in X.read_csv(G/'inputs/sampoq.csv'): samp[r['source_ticker'].replace('-','.')][r['related_name']]=r
    items=[(t,v,dict(samp.get(t,{}))) for t,v in sorted(L.items()) if t not in ('GOOG','FOX','NWS')]
    from concurrent.futures import ProcessPoolExecutor
    out=[]
    with ProcessPoolExecutor(3) as pool:
        for r in pool.map(mine,items,chunksize=6): out+=r
    if 0:
        pass
    json.dump(out,open('/tmp/graph_mining/partners.json','w'))
    c=collections.Counter(o['sc'] for o in out); print(len(out),c,len({o['t'] for o in out}),sum(bool(o['samp']) for o in out))
    print(collections.Counter(o['h'] for o in out).most_common(80))
