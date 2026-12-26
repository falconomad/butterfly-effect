import re,sys; sys.path.insert(0,'/home/user/butterfly-effect/src'); from pathlib import Path
from globalintel import graph_links as L
G=Path('/home/user/kgi-data/graph'); F={r['ticker']:r for r in L.read_csv(G/'texts_new.csv')}; T=L.Texts(G/'text_new',F)
def f(t,p,n=6,w=330,b=120):
    k=0
    for i,s in enumerate(T.lines(t)):
        for m in re.finditer(p,s):
            a=max(0,m.start()-b); print(f'  {t}:{i} {s[a:a+w]}'); k+=1; break
        if k>=n: break
    if not k: print('  ',t,'NONE',p)
if __name__=='__main__':
    for l in sys.stdin:
        l=l.rstrip('\n')
        if not l: continue
        x=l.split('\t'); print('#',l); f(x[0],x[1],int(x[2]) if len(x)>2 else 5)
