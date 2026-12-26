import sys,re; sys.path.insert(0,'/tmp/graph_mining'); from find import T,F
G=r'(fuel|diesel|natural gas|crude|oil|commodit|copper|alumin|steel|wheat|corn|cocoa|coffee|sugar|nickel|silver|gold|propane|power|electricity|energy|grain|soybean|cattle|hog|cotton|resin|palladium|platinum|zinc|raw material)'
P=re.compile(rf'(?i)(hedg|swap|forward contract|futures|derivative|fixed[- ]price|collar)[^.]{{0,160}}\b{G}|\b{G}[^.]{{0,160}}(hedg|swap|forward contract|futures|derivative|fixed[- ]price|collar)')
A=re.compile(r'(?i)\d+(\.\d+)?%|\d+ percent|\$ ?[\d,.]+ (million|billion)|do not (currently )?(hedge|use|enter)|does not (currently )?(hedge|use|enter)|not (currently )?(hedg|a party|parties)|we (use|enter|hedge|purchase)|Company (uses|enters|hedges|purchases)')
B=re.compile(r'(?i)accounting for|ASC|FASB|level [123]|fair value of (the|our) .*(determined|based)|pension|clearing|clients|trading revenue|ineffective|goodwill|gold standard|credit risk|counterpart|forward-looking|interest rate swaps? (agreements? )?(to|are)|insurance|net investment hedg|foreign currency forward')
n=0
for t in F:
    r=[]
    for i,s in enumerate(T.lines(t)):
        if '|' in s: continue
        for q in re.split(r'(?<=[a-z\)%\d]\.)\s+(?=[A-Z])',s):
            if 50<len(q)<420 and P.search(q) and A.search(q) and not B.search(q):
                sc=3*bool(re.search(r'(?i)\d+(\.\d+)?%|\d+ percent|do(es)? not (currently )?(hedge|use|enter|have)|no (fuel|commodity) hedg',q))+2*bool(re.search(r'(?i)hedg',q))+bool(re.search(r'\b20(26|27)\b',q))-(len(q)>300)
                r.append((sc,i,q))
    r.sort(key=lambda x:-x[0])
    if r and r[0][0]>=2: n+=1; print(t,r[0][1],r[0][2][:300])
print(n)
