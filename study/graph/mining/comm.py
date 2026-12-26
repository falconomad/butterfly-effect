# ruff: noqa
# Rules that proposed sentences to the reader. Kept as they ran; see docs/graph.md.
import sys,re,gzip,json,collections
sys.path.insert(0,'/tmp/graph_mining')
from partners import *
from concurrent.futures import ProcessPoolExecutor
C={'copper':r'copper','steel':r'(?<!stainless )steel|stainless steel','aluminium':r'alumin[iu]u?m','natural_gas':r'natural gas','crude_oil':r'crude oil|petroleum(?!-based)|\boil prices','diesel_and_fuel':r'diesel|jet fuel|gasoline|fuel oil|marine fuel|fuel (?:costs|prices|expense)','electricity':r'electricity','coal':r'\bcoal\b','uranium':r'uranium','lithium':r'lithium(?!-ion)','cobalt':r'cobalt','nickel':r'nickel','rare_earths':r'rare[- ]earth','helium':r'helium','titanium':r'titanium(?! dioxide)','titanium_dioxide':r'titanium dioxide|TiO2','gold':r'\bgold\b','silver':r'\bsilver\b','palladium':r'palladium','platinum':r'platinum','zinc':r'\bzinc\b','tungsten':r'tungsten','gallium_germanium':r'gallium|germanium|indium phosphide','silicon':r'polysilicon|silicon wafers|raw wafers','tantalum':r'tantalum','neon_and_gases':r'\bneon\b|xenon|krypton','cocoa':r'cocoa','sugar':r'\bsugar\b','wheat':r'\bwheat\b|\bflour\b','corn':r'\bcorn\b','soybeans':r'soybean','coffee':r'coffee beans|green coffee|\bcoffee\b','dairy':r'\bdairy\b|\bcheese\b|\bmilk\b|\bbutter\b','beef':r'\bbeef\b|\bcattle\b','pork':r'\bpork\b|\bhogs?\b','poultry':r'chicken|poultry|\bturkey\b','cotton':r'\bcotton\b','vegetable_oils':r'vegetable oils?|palm oil|edible oils?','pulp_and_paper':r'\bpulp\b|paperboard|corrugate|recycled fiber|wood fiber','lumber':r'lumber|\btimber\b','resins_and_plastics':r'\bresins?\b|polyethylene|polypropylene|\bPET\b|plastics?','rubber':r'\brubber\b','cement':r'\bcement\b','ammonia_fertiliser':r'ammonia|fertilizer','phosphate_potash':r'phosphate|potash','ethylene_petrochemicals':r'ethylene\b|petrochemical|petroleum-based|benzene|propylene','semiconductors':r'semiconductors?|integrated circuits|memory chips|\bDRAM\b|microcontroller','glass':r'\bglass\b','leather':r'leather','tobacco_leaf':r'tobacco leaf|leaf tobacco','potatoes':r'potatoes','oats':r'\boats\b','nuts':r'peanuts|almonds|\bnuts\b','hydrogen':r'\bhydrogen\b','iodine_bromine':r'bromine|iodine','isotopes':r'isotopes?|molybdenum','lead':r'\blead\b(?= ?[,)]|,? (?:and|acid))'}
TR=re.compile(r"raw materials?|commodit|ingredients|purchase[sd]?|depend|rel(?:y|ies) on|suppl(?:y|ies|iers)|input|procure|source[sd]?|components|price of|prices of|cost of|costs of|consum|hedg|swap|used in|exposed|exposure|volatil",re.I)
ST=re.compile(r"(principal|primary|key|main|major|significant|most important|basic|essential).{0,40}(raw materials?|commodit|ingredients|inputs|materials|components)|(raw materials?|commodities|ingredients|materials).{0,80}(include|such as|are|consist|including|like|used)|we (purchase|use|buy|consume|depend|rely)|the company (purchases|uses|buys|consumes|depends|relies)|(purchases?|exposed|exposure).{0,60}(price|commodit)|price(s)? of .{0,80}(affect|impact|fluctuat|volatil|increase)|(increase|fluctuation|change|volatil|shortage)s?.{0,40}(price|cost|availab|supply).{0,60} of",re.I)
MK=re.compile(r"(we|company|our|segment|subsidiar).{0,60}(produce|explor|mine[sd]?|mining|refin|manufactur|sell|market)|producer of|production of|(world|nation|country)['’]s largest|sales of|reserves",re.I)
NO=re.compile(r"customers in the|competit|Exhibit|emission|climate|lawsuit|litigation|court|director|index",re.I)
RX={k:re.compile(v,re.I) for k,v in C.items()}
def job(a):
    t,acc=a; best={}
    for ln,s in sentences(gzip.decompress((G/'text'/f'{acc}.txt.gz').read_bytes()).decode()):
        if len(s)>900 or ' | ' in s and len(s)>400: continue
        if not TR.search(s): continue
        st=bool(ST.search(s)); no=bool(NO.search(s))
        hit=[k for k,r in RX.items() if r.search(s)]
        if not hit: continue
        sc=3*st+min(3,len(hit))*0.7+bool(re.search('raw material|commodit|ingredient',s,re.I))-2*no-(len(s)>500)+bool(re.search(r'\bwe\b|\bour\b|the company',s,re.I))
        for k in hit:
            if k not in best or sc>best[k][0]: best[k]=(sc,ln,s)
    return t,best
if __name__=='__main__':
    L=latest(); it=[(t,v['acc']) for t,v in sorted(L.items()) if t not in('GOOG','FOX','NWS')]
    from collections import OrderedDict
    out=[];idx={};n=0;links=0
    with ProcessPoolExecutor(3) as p:
        for t,b in p.map(job,it,chunksize=8):
            g=OrderedDict()
            for k,(sc,ln,s) in sorted(b.items(),key=lambda x:(-x[1][0],x[1][1])):
                if sc>=4: g.setdefault((ln,s),[]).append(k)
            for (ln,s),ks in list(g.items())[:6]:
                n+=1; idx[n]=dict(t=t,ks=ks,ln=ln,s=s); links+=len(ks)
                m=min(RX[k].search(s).start() for k in ks); a=max(0,m-150)
                out.append(f"{n} {t} [{' '.join(ks)}] {('…' if a else '')+s[a:a+300]}")
    json.dump(idx,open('/tmp/graph_mining/cidx.json','w')); open('/tmp/graph_mining/comm.txt','w').write('\n'.join(out)); print(n,links,sum(map(len,out)),len({v['t'] for v in idx.values()}))
