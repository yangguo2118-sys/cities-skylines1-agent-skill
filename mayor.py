"""CS1 direct client. All coordinates in game metres. Python 3.10+."""
import argparse,collections,hashlib,json,math,time,uuid,os
from pathlib import Path
from urllib.request import Request,build_opener,ProxyHandler

http=build_opener(ProxyHandler({}))
def api(route,body=None):
    data=None if body is None else json.dumps(body,allow_nan=False).encode()
    req=Request('http://127.0.0.1:32123/'+route,data,{'Content-Type':'application/json'})
    with http.open(req,timeout=45) as r:
        result=json.load(r)
    if not result.get('ok'):
        raise ValueError(result)
    return result

def snapshot():
    s=api('state/summary')
    p=s['mayor']
    p.update(cashEstimate=p['cashRaw']/100,deltaEstimate=p['deltaRaw']/100)
    return s

def monitor(file,count,interval):
    with open(file,'a',encoding='utf8') as out:
        for i in range(count):
            if i: time.sleep(max(1,interval))
            s=snapshot()
            s['wallTime']=time.time()
            print(json.dumps(s),file=out,flush=True)
            print(s['gameTime'],s['mayor'],s['demand'],flush=True)

def xy(p): return complex(p['x'],p['z'])
def point(p): return dict(x=round(p.real,3),z=round(p.imag,3))
def dot(a,b): return (a*b.conjugate()).real
def dist(p,a,b):
    v=b-a
    return abs(p-a-v*max(0,min(1,dot(p-a,v)/max(abs(v)**2,1e-8))))
def samples(a,b):
    n=math.ceil(abs(b-a)/8)
    return [a+(b-a)*i/n for i in range(n+1)]

class Graph:
    def __init__(self,data):
        self.roads=data['segments']
        if data['total']!=len(self.roads): raise ValueError('Incomplete road snapshot')
        self.adj=collections.defaultdict(set)
        self.cells=collections.defaultdict(list)
        self.ids={}
        for r in self.roads:
            a,b=r['startNodeId'],r['endNodeId']
            self.adj[a].add(b)
            self.adj[b].add(a)
            self.ids[r['id']]=r
            for k,l in [('start','middle'),('middle','end')]:
                u,v=xy(r[k]),xy(r[l])
                for cell in {self.cell(p) for p in samples(u,v)}:
                    self.cells[cell].append((r,u,v))
        self.sizes={}
        for a in self.adj:
            if a in self.sizes: continue
            seen={a}
            todo=[a]
            while todo:
                new=self.adj[todo.pop()]-seen
                seen.update(new)
                todo.extend(new)
            self.sizes.update(dict.fromkeys(seen,len(seen)))
        self.digest=hashlib.sha256(json.dumps([[r[k] for k in ('id','startNodeId','endNodeId','start','middle','end','prefab')] for r in self.roads],sort_keys=True).encode()).hexdigest()
    @staticmethod
    def cell(p): return math.floor(p.real/64),math.floor(p.imag/64)
    def stats(self):
        return dict(segments=len(self.roads),nodes=len(self.adj),
                    components=sum(n//size for size,n in collections.Counter(self.sizes.values()).items()),
                    ends=sum(len(x)==1 for x in self.adj.values()),
                    junctions=sum(len(x)>=3 for x in self.adj.values()))
    def clear(self,p,anchors):
        x,y=self.cell(p)
        for i in range(x-1,x+2):
            for j in range(y-1,y+2):
                for r,u,v in self.cells[i,j]:
                    if dist(p,u,v)>=26: continue
                    if not any(r[k+'NodeId']==node and abs(p-xy(r[k]))<=26
                               for node in anchors for k in ('start','end')): return False
                    if abs(p-xy(r['start']))<3 and r['startNodeId'] not in anchors: return False
                    if abs(p-xy(r['end']))<3 and r['endNodeId'] not in anchors: return False
        return True
    def layout(self,id,side,rows):
        if side not in (-1,1) or rows not in (1,2,3): raise ValueError('Bad grid')
        r=self.ids[id]
        a,b=xy(r['start']),xy(r['end'])
        anchors=[r['startNodeId'],r['endNodeId']]
        if r['prefab'] not in ('Basic Road','Gravel Road','Medium Road') or r['problems']: return
        if not 64<=abs(a-b)<=112 or abs(xy(r['middle'])-(a+b)/2)>3: return
        if abs(r['start']['y']-r['end']['y'])>abs(a-b)*.08: return
        if any(len(self.adj[n])>3 for n in anchors): return
        step=(b-a)*1j*side*80/abs(b-a)
        # Reject acute joins and overlapping roads even inside endpoint buffers.
        for n,p in zip(anchors,[a,b]):
            for other,u,v in self.cells[self.cell(p)]:
                if n in (other['startNodeId'],other['endNodeId']) and min(abs(u-p),abs(v-p))<.1:
                    d=u+v-2*p
                    if dot(d,step)>.50*abs(d)*80: return
        edges=[]
        for _ in range(rows):
            c,d=a+step,b+step
            edges.extend([(a,c),(b,d),(c,d)])
            a,b=c,d
        if not all(self.clear(p,anchors) for u,v in edges for p in samples(u,v)): return
        return dict(graph=self.digest,base=id,side=side,rows=rows,anchors=anchors,
                    commands=[dict(type='build-road',roadPrefab='Basic Road',start=point(u),end=point(v)) for u,v in edges])
    def options(self,center,rows):
        largest=max(self.sizes.values(),default=0)
        for r in sorted(self.roads,key=lambda r:abs(xy(r['middle'])-center)):
            if self.sizes[r['startNodeId']]!=largest: continue
            for side in (1,-1):
                plan=self.layout(r['id'],side,rows)
                if plan: yield plan

def survey(plan):
    lines=[samples(xy(c['start']),xy(c['end'])) for c in plan['commands']]
    pts=list(dict.fromkeys(p for line in lines for p in line))
    result=api('state/survey',dict(points=[dict(p=point(p)) for p in pts]))['samples']
    heights=dict(zip(pts,[p['cm']/100 for p in result],strict=True))
    if any(p['blocked'] for p in result): return False
    for line in lines:
        for a,b in zip(line,line[1:]):
            if abs(heights[b]-heights[a])>.08*abs(a-b): return False
    return True

def live(): return Graph(api('state/networks?service=Road&limit=5000'))
def checkpoint():
    name='Mayor-'+uuid.uuid4().hex[:12]
    path=Path(os.environ['LOCALAPPDATA'])/'Colossal Order/Cities_Skylines/Saves'/(name+'.crp')
    api('commands/save',dict(name=name))
    previous=0
    for _ in range(90):
        time.sleep(1)
        if path.exists():
            size=path.stat().st_size
            if previous==size and size>0:
                print('Checkpoint',path,flush=True)
                return
            previous=size
    raise TimeoutError('Save unconfirmed')

def verify(plan,result,g):
    nodes={}
    if result['executed']!=len(plan['commands']): raise ValueError(result)
    for c,item in zip(plan['commands'],result['results'],strict=True):
        r=g.ids[item['result']['segmentId']]
        if r['prefab']!=c['roadPrefab']: raise ValueError(r)
        for k in ('start','end'):
            p=xy(c[k])
            n=r[k+'NodeId']
            if abs(xy(r[k])-p)>1 or nodes.setdefault(p,n)!=n: raise ValueError('Disconnected junction')
    if list(nodes.values())[::2][:2]!=plan['anchors'] or len(set(nodes.values()))!=len(nodes):
        raise ValueError('Incorrect node reuse')

def execute(plan,write):
    g=live()
    if plan!=g.layout(plan['base'],plan['side'],plan['rows']) or not survey(plan):
        raise ValueError('Stale or unsafe plan')
    def batch(dry):
        return api('commands/batch',dict(dryRun=dry,stopOnError=True,
                     commands=[dict(c,dryRun=dry) for c in plan['commands']]))
    preview=batch(True)
    if not all(x['result'].get('dryRun') for x in preview['results']): raise ValueError(preview)
    if not write: return print(preview)
    if not snapshot()['simulation']['paused']: raise ValueError('Pause first')
    checkpoint()
    if not snapshot()['simulation']['paused'] or live().digest!=g.digest or not survey(plan):
        raise ValueError('Changed during save')
    result=batch(False)
    verify(plan,result,live())
    print('Verified',result)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('mode',choices=['watch','plan','check','build'])
    parser.add_argument('--offline',type=Path)
    parser.add_argument('--file',type=Path,default=Path('plan.json'))
    parser.add_argument('--center',type=float,nargs=2,default=(0,0))
    parser.add_argument('--rows',type=int,default=1)
    parser.add_argument('--count',type=int,default=1)
    parser.add_argument('--interval',type=float,default=10)
    parser.add_argument('--log',default='history.jsonl')
    parser.add_argument('--sandbox-save',action='store_true')
    args=parser.parse_args()
    if args.mode=='watch': monitor(args.log,args.count,args.interval)
    elif args.mode=='plan':
        graph=Graph(json.loads(args.offline.read_bytes())) if args.offline else live()
        print(graph.stats())
        for i,plan in enumerate(graph.options(complex(*args.center),args.rows)):
            if i>=30: break
            if args.offline or survey(plan):
                args.file.write_text(json.dumps(plan,indent=2))
                print(plan)
                break
        else: raise SystemExit('No candidates')
        if i>=30: raise SystemExit('No safe candidate in first 30')
    else:
        if args.mode=='build' and not args.sandbox_save: parser.error('Test saves only: --sandbox-save')
        execute(json.loads(args.file.read_bytes()),args.mode=='build')
