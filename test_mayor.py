import unittest,time,json,os
from unittest.mock import patch
from pathlib import Path
import mayor as m

def road(i,a,b,u,v):
    return dict(id=i,startNodeId=a,endNodeId=b,start=m.point(u)|dict(y=0),
                end=m.point(v)|dict(y=0),middle=m.point((u+v)/2),prefab='Basic Road',problems='')
def graph(*rs): return m.Graph(dict(total=len(rs),segments=list(rs)))
base=road(1,1,2,0j,96+0j)
g=graph(base)
plan=g.layout(1,1,2)

class Tests(unittest.TestCase):
    def test_grid(self):
        self.assertEqual(len(plan['commands']),6)
        self.assertEqual(len(g.layout(1,-1,3)['commands']),9)
    def test_crossing(self):
        self.assertFalse(graph(base,road(2,3,4,-40+50j,140+50j)).layout(1,1,1))
    def test_acute(self):
        self.assertFalse(graph(base,road(2,1,3,0j,15+70j)).layout(1,1,1))
    def test_truncated(self):
        with self.assertRaises(ValueError): m.Graph(dict(total=3,segments=[base]))
    def test_terrain(self):
        for blocked,cm,ok in [(True,0,False),(False,500,False),(False,0,True)]:
            def mock(route,data):
                return dict(samples=[dict(cm=cm if i else 0,blocked=blocked)
                                     for i in range(len(data['points']))])
            with patch.object(m,'api',mock): self.assertEqual(m.survey(plan),ok)
    def test_stale(self):
        with patch.object(m,'live',return_value=g),self.assertRaises(ValueError):
            m.execute(plan|dict(graph='stale'),True)
    def test_roundtrip(self):
        nodes={0j:1,96+0j:2}
        roads=[base]
        calls=[]
        def mock(route,data):
            calls.append(route)
            items=[]
            for c in data['commands']:
                if not data['dryRun']:
                    a,b=m.xy(c['start']),m.xy(c['end'])
                    roads.append(road(len(roads)+1,nodes.setdefault(a,len(nodes)+1),
                                      nodes.setdefault(b,len(nodes)+1),a,b))
                items.append(dict(result=dict(segmentId=len(roads),dryRun=data['dryRun'])))
            return dict(results=items,executed=len(items))
        with patch.object(m,'live',side_effect=lambda:graph(*roads)),patch.object(m,'api',mock),patch.object(m,'checkpoint') as save,patch.object(m,'survey',return_value=True),patch.object(m,'snapshot',return_value=dict(simulation=dict(paused=True))):
            m.execute(plan,True)
            save.assert_called_once()
            self.assertEqual(len(calls),2)
            self.assertEqual(len(roads),7)
            roads[-1]['endNodeId']=999
            with self.assertRaises(ValueError):
                m.verify(plan,dict(executed=6,results=[dict(result=dict(segmentId=i)) for i in range(2,8)]),graph(*roads))
    def test_city(self):
        file=os.environ.get('MAYOR_ROAD_SNAPSHOT')
        if not file or not Path(file).exists(): self.skipTest('Set MAYOR_ROAD_SNAPSHOT to a road snapshot')
        start=time.perf_counter()
        city=m.Graph(json.loads(Path(file).read_bytes()))
        p=next(city.options(0j,2))
        print(city.stats(),p['base'],round(time.perf_counter()-start,3),'seconds')
        self.assertEqual(len(city.roads),2264)

if __name__=='__main__': unittest.main()
