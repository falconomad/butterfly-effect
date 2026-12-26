import sys,re,csv,json; sys.path.insert(0,'/tmp/graph_mining'); from find import T,F
sys.argv=['x','/tmp/us_new.csv']; exec(open('/tmp/graph_mining/mkus.py').read().split("num=lambda")[0].replace('OLD=list','OLD=list')); num=lambda x: float(x.replace(',',''))
def yr(d): return str(int(d[:4])-(d[5:7]=='01' and d[8:10]<'08'))
def fy(t): return yr(F[t]['fiscal_year_end'])
us={r['ticker']:r for r in csv.DictReader(open('/tmp/us_new.csv'))}
ok,no=json.load(open('/tmp/graph_mining/geoc.json'))
M=[l.split('\t') for l in '''MMM	CN	2,951/24,948	China/Hong Kong | 2,951
A	CN	1,224/6,948	China including Hong Kong | 1,224
AAPL	JP	30,908/478,834	Japan | 30,908
DHR	CN	.11	In 2025 we generated approximately 11% of our sales
DD	CN	.10	a market that represented approximately 10 percent of the Company
GLW	CN	4,971/16,408	China | 4,971
GLW	JP	682/16,408	Japan | 682
GLW	TW	1,032/16,408	Taiwan | 1,032
GLW	KR	420/16,408	Korea | 420
GLW	DE	463/16,408	Germany | 463
GLW	CA	236/16,408	Canada | 236
GLW	MX	109/16,408	Mexico | 109
EXPD	CN	.19	as we generated 19% and 22% of our revenues
MCHP	CN	.18	including 18% in China and 15% in Taiwan
MCHP	TW	.15	including 18% in China and 15% in Taiwan
PPG	CN	.10	Net sales recognized in China represented 10%
PPG	MX	.11	Net sales recognized in Mexico represented 11%
PFE	CN	.05	(representing 5% and 4% of total revenues
SBAC	BR	.136	Site leasing revenue in Brazil represented 13.6%
TDY	CN	.04	Our net sales to China-based customers represented approximately 4%
TXN	DE	.10	Revenue from end customers headquartered in Germany was 10%
UBER	GB	10,609/52,017	United Kingdom | 6,522 | 8,373 | 10,609
UHS	GB	.06	UK Revenue | 0 | 0% | 1,001,356
WMT	CN	24,623/713,163	China | 24,623
WMT	CA	23,724/713,163	Canada | 23,724
XOM	CA	27,363/323,905	Canada | 27,363
ZBRA	DE	864/5,396	Germany | 864
KEYS	CN	938/5,375	Year ended October 31, 2025 | $1,869 | $938
VLTO	CN	336/5,503	China | 336
VLTO	DE	281/5,503	Germany | 281
EMR	CN	1,773/18,982	while Asia, Middle East & Africa includes sales in China of $1,773
COHR	CN	813,377/7,118,181	China | 813,377
COHR	JP	390,373/7,118,181	Japan | 390,373
NWSA	GB	1.3/9.028	Revenues include approximately $1.3 billion for fiscal 2026
NWSA	AU	2.4/9.028	Revenues include approximately $2.4 billion for fiscal 2026
NWS	GB	1.3/9.028	Revenues include approximately $1.3 billion for fiscal 2026
NWS	AU	2.4/9.028	Revenues include approximately $2.4 billion for fiscal 2026
NKE	CN	5,847/NKE	Greater China | 5,847
ZTS	CN	227/ZTS	China | $227
ZTS	BR	393/ZTS	Brazil | $393
ZTS	CA	290/ZTS	Canada | $290
ZTS	DE	236/ZTS	Germany | $236
ZTS	FR	165/ZTS	France | $165
ZTS	JP	154/ZTS	Japan | $154
ZTS	MX	160/ZTS	Mexico | $160'''.split('\n')]
TOT=json.load(open('/tmp/graph_mining/tot.json'))
out={}
for t,c,p,l,y,a,amt,same,h in ok+no:
    q=re.sub(r'\s*\u200b\s*',' ',h) if h else f"{l}: {amt:,.1f} of total {amt/p:,.1f} ($ millions; tagged country:{c})"
    if h and T and q not in ' \n'.join(T.lines(t)) : q=q[:250]
    out[t,c]=[t,c,round(p,4),yr(y),a,q,us[t]['measured_by'] if 'by sale origin' not in us[t]['measured_by'] else "seller's own site"]
for t,c,p,w in M:
    i,q=show(t,w)
    if '/' in p:
        a,b=p.split('/'); x=num(a)/(TOT[b] if b in TOT else num(b))
    else: x=float(p)
    out[t,c]=[t,c,round(x,4),fy(t),F[t]['accession'],q,us[t]['measured_by']]
for c,l in(('CN','China | $4,048,358'),('TW','Taiwan | 3,643,742'),('KR','Korea | 1,833,836'),('JP','Japan | 915,111')):
    i,q=show('KLAC',l); v=num(l.split('| ')[1].strip('$'))/13579476; out['KLAC',c]=['KLAC',c,round(v,4),2026,F['KLAC']['accession'],q,'ship-to place']
i,q=show('NXPI','For 2025, the largest impacts from the change were to the United States')
out['NXPI','CN']=['NXPI','CN',round(2036/.43/12269,3),2025,F['NXPI']['accession'],q,'ship-to place, worked back from 2,036 of 12,269 by sale origin']
i,q=show('TXN','while revenue from products shipped into China represented about 50%') ; out['TXN','CN'][5]=q; out['TXN','CN'][6]='customer headquarters; products shipped into China are about 50%'
i,q=show('NVDA','In fiscal year 2026, we estimate 76% of Data Center revenue'); out['NVDA','TW'][6]='customer headquarters; most of it ends up with US and European users'; out['NVDA','TW'][5]=q
for t,c in list(out):
    if t=='MU' : out[t,c][6]='customer headquarters'
    if t=='DAL': out[t,c][6]=''
for k in out:
    if out[k][6].startswith('Two measures'): out[k][6]='customer headquarters'
R=sorted(out.values(),key=lambda x:(x[0],-x[2]))
R=[r for r in R if 0<r[2]<=1]
with open('/home/user/butterfly-effect/data/country_sales.csv','w',newline='') as f:
    w=csv.writer(f,lineterminator='\n'); w.writerow('ticker country share fiscal_year source quote measured_by'.split()); w.writerows(R)
import collections; print(len(R),len({r[0] for r in R}),collections.Counter(r[1] for r in R).most_common(12))
for r in R:
    if r[2]>.25: print(r[0],r[1],r[2],r[3],r[6][:20],r[5][:90])
s=collections.Counter()
for r in R: s[r[0]]+=r[2]
for t,v in s.items():
    u=us[t]['us_share']; 
    if v+float(u or us[t]['us_low'] or 0)>1.03: print('OVER',t,v,u)
