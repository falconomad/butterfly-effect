import re,glob,collections,json
out=[]
for p in sorted(glob.glob('wiki/*.txt')):
    day=int(p[5:7]);sec='';stack={}
    L=open(p).read().split('\n')
    for i,l in enumerate(L):
        if m:=re.match(r"'''(.+?)'''",l.strip()): sec=m[1];stack={};continue
        if not (m:=re.match(r'(\*+)\s*(.*)',l)): continue
        n=len(m[1]);t=m[2]
        urls=re.findall(r'\[(https?://\S+)',t)
        clean=re.sub(r'\[https?://[^\]]*\]','',t);clean=re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]',r'\1',clean);clean=re.sub(r"''+|<[^>]*>|\{\{[^}]*\}\}",'',clean).strip()
        stack={k:v for k,v in stack.items() if k<n}
        if urls and len(clean)>30: out.append({'day':f'2026-12-{day:02}','section':sec,'topic':[v for k,v in sorted(stack.items())],'text':clean,'urls':urls})
        else: stack[n]=clean
json.dump(out,open('wiki.json','w'),indent=0,ensure_ascii=False)
print(len(out),collections.Counter(o['section'] for o in out),collections.Counter(o['day'] for o in out))
