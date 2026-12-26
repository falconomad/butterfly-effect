import requests,time,io
class R(io.RawIOBase):
    """Seekable range reader: one resolve on the hub, then only the CDN."""
    def __init__(s,url,block=1<<20):
        s.src=url; s.sess=requests.Session(); s.url=None; s._res(); s.pos=0; s.block=block; s.got=0
    def _res(s):
        for k in range(8):
            r=s.sess.head(s.src,allow_redirects=False,timeout=60)
            if r.status_code==302:
                s.url=r.headers['location']; s.size=int(r.headers.get('x-linked-size') or 0); assert s.url.startswith('https://us.aws.cdn.hf.co/'),s.url[:60]; s.t=time.time(); return
            if r.status_code==200: s.url=s.src; s.size=int(r.headers['content-length']); return
            print('hub',r.status_code,r.headers.get('retry-after'),r.headers.get('ratelimit'),flush=True); time.sleep(60*(k+1))
        raise SystemExit('hub refused')
    def readable(s): return True
    def seekable(s): return True
    def seek(s,o,w=0): s.pos=o if w==0 else s.pos+o if w==1 else s.size+o; return s.pos
    def tell(s): return s.pos
    def rng(s,a,b):
        for k in range(6):
            try:
                r=s.sess.get(s.url,headers={'Range':f'bytes={a}-{b-1}'},timeout=300)
                if r.status_code==206: s.got+=len(r.content); return r.content
                if r.status_code==403: s._res()
            except requests.RequestException as e: print('retry',str(e)[:80],flush=True)
            time.sleep(3*(k+1))
        raise SystemExit('cdn failed')
    def read(s,n=-1):
        if n<0: n=s.size-s.pos
        n=min(n,s.size-s.pos)
        if n<=0: return b''
        d=s.rng(s.pos,s.pos+n); s.pos+=len(d); return d
    def readinto(s,b): d=s.read(len(b)); b[:len(d)]=d; return len(d)
