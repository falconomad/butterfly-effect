import sys,csv
from pathlib import Path
sys.path.insert(0,'/home/user/butterfly-effect/src')
from globalintel import exposures as X
G0=Path('/home/user/kgi-data/graph'); D=X.DATA
class _G(type(G0)):
    pass
import os
G=Path('/tmp/graph_mining/G'); G.mkdir(exist_ok=True)
for a,b in (('text','text_new'),('inputs','inputs')):
    if not (G/a).exists(): os.symlink(G0/b,G/a)
def latest(): return {r['ticker']:r for r in X.read_csv(G0/'texts_new.csv')}
