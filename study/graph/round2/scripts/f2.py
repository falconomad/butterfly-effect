# lines "TICKER ~ regex ~ max": prints line number and the sentence that matches
import sys,re; sys.path.insert(0,'/tmp/graph_mining'); from find import T
def sents(s): return re.split(r'(?<=[a-z\)%\d”\.]\.|[a-z\)%\d”]\.)\s+(?=[A-Z“])',s)
if __name__=='__main__':
  for l in sys.stdin:
    x=[a.strip() for a in l.split(' ~ ')]
    if len(x)<2: continue
    n=0
    for i,s in enumerate(T.lines(x[0])):
        if n>=int(x[2]): break
        if '|' in s: continue
        for q in sents(s):
            if len(q)<430 and re.search(x[1],q): print(x[0],i,q); n+=1; break
