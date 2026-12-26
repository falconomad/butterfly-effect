# writes study/graph/round2/quotes.tsv: ticker, measure, line in the held text, exact words
import json,re,sys; sys.path.insert(0,'/tmp/graph_mining'); from find import T; from f2 import sents
D='/tmp/graph_mining/'; r1=json.load(open(D+'reg.json')); r2=json.load(open(D+'reg2.json'))
OK='''AOS ABT ABBV AMD A ALB ALGN ALLE AEE AEP AXP AIG AWK AMP APH ANET ACGL ARES T ATO ADSK BAC BAX BDX BIIB BNY BSX BR CHRW COF CAH CVNA CBOE COR CNP CRL CHTR LNG CB CI CINF CTAS C CLX CME CMS CMCSA FIX ED CEG COO CRH CRWD CSX CMI DHR DRI DDOG DAL DXCM DLTR D DPZ DHI DUK DD ECHO EW ETR EQT EG EVRG ES FFIV FRT FDX FITB FSLR FE GE GEHC GEN GNRC GM GILD GPN HIG HAS HCA HSY HPE HLT HBAN HII IDXX ILMN INCY PODD ICE ISRG JBHT JBL JKHY KEY KHC LHX LH LVS LEN LITE MTB MCK META MET MRNA MCO MS MSI MRK NTAP NWSA NWS NEE NSC NTRS NCLH NRG NVDA NVR OKTA ODFL OKE PLTR PANW PYPL PFE PNW PNC PPL PFG PG PGR PRU PEG RL RJF REG REGN RSG RMD RVTY RTX STX SKYD SWKS SJM SOLV LUV STT STE SYF SNPS SYY TSLA TXT TMO TRV TFC TWLO USB UNP UAL UPS UNH VTR VZ VRT VTRS WRB WAT WEC WFC WMB WYNN XYL ZTS WAB WM'''.split()
P2=dict(x.rsplit(':',1) for x in '''LNT:0 AMT:0 BXP:0 CDNS:2 CCL:0 CPT:1 BE:0 ADP:0 BMY:2 BRK.B:0  CCI:0 DVA:1 DLR:2 EIX:1 EQIX:0 ESS:0 EOG:0 ECL:2 EXR:0 DOC:1 IBKR:0 INVH:0 IRM:1 KIM:0 L:1 LMT:1 MPC:1 MLM:2 NEM:1 NI:1 OXY:1 PLD:0 PSX:0 PWR:0 O:1 RF:1 RKT:0 SBAC:0 SPG:1 SRE:1 UDR:2 VLO:0 VMRK:0 VICI:0 WST:0 WY:0 WELL:2 SWK:0 AXON:0 URI:2 SCHW:2 HOOD:1 PSA:0 HST:1 BA:0 BKR:0 GS:0 TT:1 APD:0 AVGO:1 AMAT:1 ADM:1 AVY:1 BF.B:0 CAT:1 CVX:0 CIEN:0 COP:0 STZ:0 COST:0 DE:0 DVN:1 DOV:0 EME:0 EMR:0 HRL:0 HWM:0 IBM:0 ITW:1 IR:0 IFF:1 JCI:2 KMB:0 KR:0 LII:1 LYB:0 MTD:1 MDLZ:0 NUE:1 ON:1 OTIS:1 PCAR:1 PKG:0 PAYX:1 PHM:0 QCOM:0 ROK:1 SLB:1 NOW:1 SHW:1 SNA:0 TTWO:1 TEL:1 TDY:0 TDG:0 TRMB:1 TSN:0 ZBRA:1  SBUX:0 '''.split())
L={'MO':140,'CVS':325,'GD':254,'NOC':238,'BEN':87,'JPM':93,'KMI':342,'JNJ':181,'V':175,'MA':479,'MSFT':453,'GOOGL':334,'GOOG':0,'AMZN':317,'AAPL':176,'PCG':373,'DGX':335,'IQV':324,'SMCI':198,'UHS':422,'PM':252,'CNC':611,'ELV':216,'HUM':439,'LLY':323,'WTW':265}
L2={'MO':'broad authority','CVS':'highly regulated','GD':'govern','NOC':'pursuant to the Federal','BEN':'registered with','JPM':'comprehensive','KMI':'FERC index','JNJ':'varying degrees','V':'oversight and','MA':'interchange','MSFT':'Competition laws','GOOGL':'DOJ','AMZN':'general business','AAPL':'antitrust inv','PCG':'regulates','DGX':'extensive and','IQV':'must adhere','SMCI':'October 2022','UHS':'extensive','PM':'strict','CNC':'highly','ELV':'comprehensive and','HUM':'extensive','LLY':'The IRA has','WTW':'federal level'}
H={'MMM':751,'ALLE':254,'AEE':3043,'ADM':1455,'ATO':897,'BALL':967,'CHD':260,'DRI':413,'DVN':667,'FANG':653,'EXE':899,'F':1728,'GE':865,'GM':926,'HRL':1235,'IFF':944,'JCI':179,'KMB':1457,'LII':226,'MLM':833,'MKC':129,'MNST':1015,'NCLH':1149,'NEM':4594,'NI':2327,'NUE':739,'ODFL':208,'OKE':378,'PCAR':742,'RCL':1086,'SW':509,'SBUX':1032,'SYY':1206,'TSN':93,'TJX':1277,'UAL':439,'WEC':505,'FDX':136,'DAL':199,'LUV':442,'CCL':1372}
o=[]
def put(t,m,i,q):
    q=q.strip().lstrip('•').strip(); assert q in T.lines(t)[i],(t,i,q); o.append((t,m,i,q))
for t in OK:  # best sentence of reg.py
    i,q=r1[t][0]; put(t,'regulation',i,q)
for t,k in P2.items():
    i,q=r2[t][int(k)]; put(t,'regulation',i,q)
for t,w in L2.items():
    i=L[t]; q=[s for s in sents(T.lines(t)[i]) if w in s][0]; put(t,'regulation',i,q)
i=[k for k,s in enumerate(T.lines('GOOG')) if 'For example, the DOJ and a number of state' in s][0]
put('GOOG','regulation',i,[s for s in sents(T.lines('GOOG')[i]) if 'DOJ' in s][0])
HX=re.compile(r'(?i)hedg|futures|swap|derivative|forward|commodity contract|fuel price risk|option')
for t,i in H.items():
    c=[s for s in sents(T.lines(t)[i]) if (re.search('terminated|fixed-price',s) if t in('LUV','MLM') else HX.search(s))]; put(t,'hedging',i,c[0] if c else T.lines(t)[i])
i=252; put('MU','main_plant_output',i,[s for s in sents(T.lines('MU')[i]) if 'Taiwan' in s and 'majority' in s.lower()][0])
R3={a[0].strip():a[1].strip() for a in (l.split(' ~ ') for l in open(D+'reg3.txt'))}
MORE=dict(x.split(':') for x in '''SO:513 EXC:464 XEL:742 DTE:227 VST:705 MDT:267 ZBH:126 TMUS:227 EFX:167 FICO:121 VRSK:256 COIN:155 XOM:92 FCX:159 KLAC:219 LRCX:221 TXN:187 TER:228 MRVL:219 CFG:256 FISV:180 BLK:493 KO:217 PEP:177 WMT:191 UBER:159 BKNG:166 VRSN:102 HD:235 FANG:504 CF:296 APA:441 SPGI:133 ALL:270 AFL:202 DIS:283 FOXA:254'''.split()); PAT={'FCX':'expiration of its export','UBER':'classify the Drivers','KO':'environmental protection','XOM': 'compliance with existing', 'FOXA': 'highly regulated', 'FISV': 'are subject to', 'DTE': 'regulated by the MPSC', 'EFX': 'Fair Credit', 'DIS': 'extensive regulation', 'VRSN': 'Cooperative', 'COIN': 'extensive'}
for t,i in MORE.items():
    w=PAT.get(t); q=[a for a in sents(T.lines(t)[int(i)]) if (w in a if w else re.search(R3[t],a))][0]; put(t,'regulation',int(i),q)
o.sort(); assert len({(a[0],a[1]) for a in o})==len(o)
with open('/home/user/butterfly-effect/study/graph/round2/quotes.tsv','w') as f:
    f.write('ticker\tmeasure\tline\tquote\n'); [f.write('\t'.join(map(str,x))+'\n') for x in o]
from collections import Counter; print(Counter(x[1] for x in o),len({x[0] for x in o if x[1]=='regulation'}),max(len(x[3]) for x in o))
for x in o:
    if x[1]!='regulation' or len(x[3])>450 or len(x[3])<60 or not x[3].endswith('.'): print(x[0],x[1][:3],x[2],x[3][:260],'..' if len(x[3])>260 else '')
