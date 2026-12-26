# ruff: noqa
# Rules that proposed sentences to the reader. Kept as they ran; see docs/graph.md.
import sys,gzip,re,csv,json
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from lxml import html
sys.path.insert(0,'/home/user/butterfly-effect/src')
from globalintel import exposures as X
G=Path('/home/user/kgi-data/graph'); D=X.DATA
BLOCK={'p','div','tr','li','h1','h2','h3','h4','h5','h6','table','title','br','hr','td','th'}
SP=re.compile(r'\s+')
def to_text(body):
    try: tree=html.fromstring(body)
    except ValueError: tree=html.fromstring(body.decode('utf-8','replace').encode())
    out=[];cur=[]
    def flush():
        t=SP.sub(' ',''.join(cur)).strip(); cur.clear()
        if t: out.append(t)
    def walk(root):
        # iterative walk, table rows on one line with ' | '
        stack=[(root,0)]
        while stack:
            el,st=stack.pop()
            if st==1:
                if el.tag in ('td','th'):
                    if cur and cur[-1]!=' | ': cur.append(' | ')
                elif el.tag in ('p','div','li','h1','h2','h3','h4','h5','h6','title','hr'):
                    if not intd[0]: flush()
                    else: cur.append(' ')
                elif el.tag=='tr': intd[0]-=1; flush()
                elif el.tag=='br':
                    cur.append(' ')
                if el.tail: cur.append(el.tail)
                continue
            if not isinstance(el.tag,str):
                if el.tail: cur.append(el.tail)
                continue
            tag=el.tag.lower()
            if tag in ('script','style','ix:header') or 'display:none' in (el.get('style') or '').replace(' ','').lower():
                if el.tail: cur.append(el.tail)
                continue
            if tag=='tr': flush() if not intd[0] else None; intd[0]+=1
            elif tag in ('p','div','li','h1','h2','h3','h4','h5','h6','title','hr') and not intd[0]: flush()
            stack.append((el,1))
            if el.text: cur.append(el.text)
            for c in reversed(el): stack.append((c,0))
    intd=[0]; walk(tree); flush()
    out=[re.sub(r'(\s*\|\s*)+',' | ',t).strip(' |') for t in out]
    return '\n'.join(t for t in out if t)
def job(a):
    acc,src=a; dst=G/'text'/f'{acc}.txt.gz'
    if dst.exists(): return acc,-1
    t=to_text(gzip.decompress(Path(src).read_bytes())); dst.write_bytes(gzip.compress(t.encode(),5)); return acc,len(t)
def latest():
    cons={r['Symbol']:int(r['CIK']) for r in X.read_csv(D/'inputs/constituents.csv')}
    ex={}
    rows=X.read_csv(D/'filings.csv')
    for f in ('filings_extra.csv','filings_current.csv'):
        if (G/f).exists(): rows+=X.read_csv(G/f)
    by={}
    for r in rows:
        a=r['accession'].replace('-','')
        p=next((p for p in (G/'docs'/f'{a}.gz',D/'docs'/f'{a}.gz') if p.exists()),None)
        if p and r['form'] in X.ORIGINAL:
            c=int(r['cik'])
            if c not in by or r['accepted_at']>by[c]['accepted_at']: by[c]={**r,'path':str(p),'acc':a}
    return {t:by[k] for t,c in cons.items() for k in [c if t!='XOM' else 34088] if k in by}
if __name__=='__main__':
    L=latest(); todo=sorted({(v['acc'],v['path']) for v in L.values()})
    print(len(L),len(todo))
    with ProcessPoolExecutor(3) as ex:
        z=[r for r in ex.map(job,todo,chunksize=4)]
    print(sum(n>=0 for _,n in z),sorted((n,a) for a,n in z if n>=0)[:12])
