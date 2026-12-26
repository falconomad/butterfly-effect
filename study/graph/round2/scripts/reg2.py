import sys,re,json,csv; sys.path.insert(0,'/tmp/graph_mining'); from find import T,F
d=json.load(open('/tmp/graph_mining/reg.json'))
REJ='''MMM AFL LNT MO AMT APA APP BBY BXP CBRE CDNS CCL CPT BX BE ADP BMY BRK.B COHR CCI CVS DVA DELL DLR EIX ELV EQIX ESS EOG ECL ETN ERIE EXE EXR FOXA FOX BEN FCX GPC GD DOC HSIC HUM IBKR INVH IQV IRM JPM KIM KMI LLY LIN L LMT MPC MAA MLM MRVL MA MCHP MSFT MSCI NEM NI OXY ORCL PLD PCG PSX PWR DGX O RF RKT SBAC SPG SYK SRE SMCI TKO TT UBER UDR UHS ULTA VLO VMRK VICI VMC VRTX WST WY WELL WSM YUM SBUX SWK CMG MCD CPAY GIS CSCO KKR AXON URI VLTO TMUS SCHW HOOD PSA JNJ HST TRGP BA BKR NXPI PM GS'''.split()
none=[t for t in d if not d[t]]
sec={r['Symbol']:(r['GICS Sector'],r['GICS Sub-Industry']) for r in csv.DictReader(open('/home/user/kgi-data/impact/members.csv'))}
AG=r"(FERC|FDA\b|Food and Drug|EPA\b|Environmental Protection Agency|FCC\b|Federal Communications|FAA\b|Department of Transportation|DOT\b|Federal Reserve|OCC\b|CFPB|SEC\b|CFTC|FINRA|CMS\b|Medicare|CPUC|Public (?:Utilit|Service)\w* Commission|state (?:insurance|regulatory)|ICC\b|IURC|BIS\b|EAR\b|Bureau of Industry|Export Administration|export|USDA|Department of Agriculture|FTC\b|Federal Trade|GDPR|Digital Markets|DMA\b|FAR\b|Federal Acquisition|Clean Air|Clean Water|RCRA|90%|zoning|Fair Credit|Alcohol and Tobacco|TTB|franchis|antitrust|environmental)"
B=re.compile(r"(?i)forward-looking|annual report|exhibit|lawsuit|plaintiff|settle|website|critical accounting|payout|penalty tax")
def cands(t):
    a,b=sec[t]; r=[]
    p=r'REIT.{0,120}90%|90%.{0,120}REIT|qualify as a REIT|qualification as a REIT' if 'REIT' in b else AG
    for i,s in enumerate(T.lines(t)):
        if '|' in s or i<40: continue
        for q in re.split(r'(?<=[a-z\)%\d”\.]\.|[a-z\)%\d”]\.)\s+(?=[A-Z“])',s):
            if 60<len(q)<400 and re.search(p,q) and not B.search(q):
                sc=4*bool(re.search(r"(?i)(are|is|be) (also |generally )?(\w+ly )?(subject to|regulated|governed|supervised)|required to|must",q))+3*bool(re.search(r"(?i)\b(our|we|the company|its)\b",q))+2*bool(re.search(r'(?i)extensive|comprehensive|primary|principal|significant|numerous|90%',q))-2*bool(re.search(r'(?i)\b(may|could|might|if|would)\b',q))-2*bool(re.search(r'^(This|These|In addition|Such|It|They|For example|Further|As a result)',q))-(len(q)>300)-3*bool(re.search(r'(?i)income tax|taxes',q))-(q.count('export')>0 and a!='Information Technology')
                r.append((sc,-i,q))
    r.sort(reverse=True); return [(-i,q) for s,i,q in r if s>=5][:3]
o={t:cands(t) for t in REJ+none}
json.dump(o,open('/tmp/graph_mining/reg2.json','w'))
for t,v in o.items(): print(t,*[f'\n {k} {q[:200]}' for k,(i,q) in enumerate(v)])
