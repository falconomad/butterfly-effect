import sys,re,json; sys.path.insert(0,'/tmp/graph_mining'); from find import T,F
N=r"(FERC|Federal Energy Regulatory Commission|FDA|Food and Drug Administration|EPA|Environmental Protection Agency|FCC|Federal Communications Commission|FAA|Federal Aviation Administration|DOT|Department of Transportation|STB|Surface Transportation Board|Federal Reserve|FRB|OCC|FDIC|CFPB|SEC\b|CFTC|FINRA|state insurance|insurance (?:regulat|commission|department)|departments? of insurance|CMS|Centers for Medicare|Medicare|Nuclear Regulatory Commission|NRC|public (?:utility|utilities|service) commission|PUC\b|PUCT|MPSC|CPUC|ICC\b|BIS\b|Bureau of Industry and Security|export (?:control|administration)|USDA|Department of Agriculture|FTC\b|GDPR|NHTSA|FMCSA|DEA\b|Drug Enforcement|gaming (?:commission|control|authorit)|Digital Markets Act|REIT|Federal Acquisition Regulation|ITAR|DDTC|OSHA|TTB|CARB|DFARS|Consumer Product Safety|zoning|building codes|real estate licens|franchise)"
R=re.compile(N)
S=re.compile(r"(?i)\b(subject to|regulated by|regulat(es|ed|ion)|jurisdiction|oversight|supervis|must (comply|obtain)|requires?)\b")
B=re.compile(r"(?i)forward-looking|could be subject|securities exchange act|section 1[36]|annual report|proxy|exhibit|file reports|www\.|litigation|lawsuit|complaint|settle|Rule 10b|Regulation S-K|critical accounting|website|dodd-frank.*clawback|conflict minerals|climate-related|tax (law|legislation)|safeguard rule|registrant|common stock|dividends?|XBRL|statements")
IND={}
import csv
sec={r['Symbol']:(r['GICS Sector'],r['GICS Sub-Industry']) for r in csv.DictReader(open('/home/user/kgi-data/impact/members.csv'))}
def pref(t):
    a,b=sec[t]
    if a=='Utilities': return r'FERC|Federal Energy|[Cc]ommission|PUC|NRC'
    if 'REIT' in b: return r'REIT'
    if a=='Health Care': return r'FDA|Food and Drug|CMS|Medicare|DEA'
    if 'Bank' in b: return r'Federal Reserve|FRB|OCC'
    if 'Insur' in b: return r'[Ii]nsurance'
    if a=='Financials': return r'SEC|FINRA|CFTC|Federal Reserve|CFPB|OCC'
    if 'Semi' in b: return r'BIS|[Ee]xport'
    if 'Airline' in b: return r'DOT|FAA|Department of Transportation'
    if 'Rail' in b: return r'STB|Surface'
    if a=='Energy': return r'EPA|FERC|Environmental|Federal Energy'
    if 'Aerospace' in b: return r'FAR|Federal Acq|FAA|ITAR|DFARS|export'
    if a=='Materials': return r'EPA|Environmental'
    if a=='Consumer Staples': return r'FDA|Food and Drug|USDA|FTC'
    if 'Casino' in b: return r'[Gg]aming'
    if 'Auto' in b: return r'NHTSA|EPA|CARB'
    if a=='Communication Services': return r'FCC|Federal Comm|Digital Markets|FTC|GDPR'
    if a=='Information Technology': return r'[Ee]xport|GDPR|FTC|BIS'
    return r'EPA|FDA|FTC|DOT|OSHA|FMCSA|NHTSA|Consumer Product|zoning|GDPR|export'
out={}
for t in F:
    p=re.compile(pref(t)); r=[]
    for i,s in enumerate(T.lines(t)):
        if '|' in s or i<60: continue
        for q in re.split(r'(?<=[a-z\)%\d”]\.)\s+(?=[A-Z“])',s):
            if 60<len(q)<380 and R.search(q) and S.search(q) and not B.search(q):
                sc=4*bool(p.search(q))+3*bool(re.search(r'(?i)(are|is) (also )?(extensively |heavily |highly |primarily )?(subject to|regulated|supervised)',q))+2*bool(re.search(r"(?i)\b(our|we|the company|its)\b|"+re.escape(sec and t),q))+bool(re.search(r'(?i)extensive|comprehensive|primary|principal',q))-(len(q)>280)-2*bool(re.search(r'(?i)\b(may|could|might|if)\b',q))-bool(re.search('^(This|These|In addition|Such|It|They)',q))
                r.append((sc,-i,q))
    r.sort(reverse=True)
    out[t]=[(-i,q) for s,i,q in r[:4] if s>=4]
json.dump(out,open('/tmp/graph_mining/reg.json','w'))
print(sum(bool(v) for v in out.values()),[t for t in out if not out[t]])
