import ctypes, struct, tempfile, unittest, time, threading, http.client, json
from pathlib import Path
from unittest.mock import patch
import auto_display as a
from multi_display import Controller, role_of, placement, ROLES
from multi_session import MultiManager
from server import Capture, DisplaySession, make_handler, ThreadingHTTPServer

def target(uid, virt=True, source=13, adapter=10):
    return dict(source='DISPLAY'+str(source),tech=5,friendly='VDD by MTT' if virt else 'Physical',path=(r'\\?\DISPLAY#MTT1337#1&28a6823a&0&UID'+str(uid)+'#{guid}') if virt else r'\\?\DISPLAY#BOE0AAD#1&UID'+str(uid)+'#{guid}',adapter=r'\\?\ROOT#DISPLAY#0000#{guid}' if virt else r'\\?\PCI#VEN_1002',active=True,key=(adapter,0,uid))
def d(t,kind,x,y,w,h,primary=False):
    return dict(name=t['source'],label=kind,kind=kind,targets=[t],virtual=kind=='virtual',primary=primary,left=x,top=y,width=w,height=h)
class FakeCCD:
    def __init__(self):
        self.physical=d(target(256,False,1,1),'internal',0,0,1920,1080,True)
        self.ipad=d(target(256,True,13),'virtual',540,1080,1024,768)
        self.iphone=d(target(257,True,14),'virtual',-316,1080,856,1852)
        self.all=[self.physical,self.ipad,self.iphone]; self.ds=list(self.all); self.calls=[]; self.rotated=False
    def paths(self,flag=2):
        paths=[]; modes=[]
        for dd in self.ds:
            t=dd['targets'][0]; p=a.PathInfo(); p.source.adapter.low=t['key'][0]; p.target.adapter.low=t['key'][0];p.source.id=int(t['source'][7:]);p.target.id=t['key'][2];p.target.available=1;p.target.tech=5;p.target.refresh=a.Rational(60,1);p.flags=1
            m=a.ModeInfo();m.type=1;m.id=p.source.id;m.adapter=p.source.adapter;w,h=dd['width'],dd['height']
            if self.rotated and t['key']==(10,0,257): w,h=h,w; p.target.rotation=2
            struct.pack_into('<IIIii',m,16,w,h,4,dd['left'],dd['top']);p.source.mode=len(modes);modes.append(m);p.target.mode=a.INVALID;paths.append(p)
        if flag==1:
            for dd in self.all[1:]:
                t=dd['targets'][0]
                for sid in (13,14):
                    p=a.PathInfo();p.source.adapter.low=10;p.target.adapter.low=10;p.source.id=sid;p.target.id=t['key'][2];p.target.available=1;p.target.tech=5;p.source.mode=a.INVALID;p.target.mode=a.INVALID;paths.append(p)
        return paths,modes
    def apply(self,u,paths,modes):
        self.calls.append([a.target_key(p) for p in paths]); new=[]
        for p in paths:
            original=next(d for d in self.all if d['targets'][0]['key']==a.target_key(p))
            w,h,_,x,y=struct.unpack_from('<IIIii',modes[p.source.mode],16)
            if self.rotated and a.target_key(p)==(10,0,257) and p.target.rotation in (2,4): w,h=h,w
            new.append(dict(original,left=x,top=y,width=w,height=h))
        self.ds=new
    def get_targets(self,*args,**kw): return [d['targets'][0] for d in self.all]
class CCDTests(unittest.TestCase):
    def test_independent_and_restart(self):
        f=FakeCCD()
        with tempfile.TemporaryDirectory() as temp, patch.object(a,'api',return_value=None), patch.object(a,'active_displays',side_effect=lambda:f.ds), patch.object(a,'raw_ccd',side_effect=lambda u,flags=2:f.paths(flags)), patch.object(a,'ccd_targets',side_effect=f.get_targets),patch.object(a,'apply_ccd',side_effect=f.apply):
            c=Controller(Path(temp)/'profiles.json'); c.prepare(); self.assertEqual(c.geometry(),{})
            self.assertEqual((c.on('iphone')['width'],c.geometry()['iphone']['height']),(856,1852)); self.assertEqual(c.on('ipad')['width'],1024)
            before=c.geometry()['iphone']; c.off('ipad'); self.assertEqual(c.geometry(),{'iphone':before}); c.on('ipad'); c.off('iphone'); self.assertEqual(set(c.geometry()),{'ipad'}); c.off('ipad')
            c=Controller(Path(temp)/'profiles.json'); c.prepare(); c.on('ipad'); c.on('iphone'); self.assertEqual(set(c.geometry()),{'ipad','iphone'})
            self.assertTrue(all((1,0,256) in call for call in f.calls))
    def test_rotated_source_reconnect(self):
        f=FakeCCD(); f.rotated=True
        with tempfile.TemporaryDirectory() as temp, patch.object(a,'api',return_value=None), patch.object(a,'active_displays',side_effect=lambda:f.ds), patch.object(a,'raw_ccd',side_effect=lambda u,flags=2:f.paths(flags)), patch.object(a,'ccd_targets',side_effect=f.get_targets),patch.object(a,'apply_ccd',side_effect=f.apply):
            c=Controller(Path(temp)/'profiles.json'); c.prepare()
            self.assertEqual(c.saved['iphone']['source_size'],[1852,856]); self.assertEqual(c.saved['iphone']['rotation'],2)
            self.assertEqual(c.on('iphone')['height'],1852)
            c.on('ipad'); c.off('iphone'); self.assertEqual(set(c.geometry()),{'ipad'})
            c=Controller(Path(temp)/'profiles.json'); c.prepare(); c.on('iphone'); self.assertEqual(c.geometry()['iphone']['width'],856)
            self.assertTrue(all((1,0,256) in call for call in f.calls))
    def test_reject_unrelated_source_size(self):
        from multi_display import check_source_size
        with self.assertRaises(RuntimeError): check_source_size('iphone',3840,2160,2)
        with self.assertRaises(RuntimeError): check_source_size('ipad',768,1024,2)
        with self.assertRaises(RuntimeError): check_source_size('iphone',1852,856,1)
    def test_wrong_target(self):
        self.assertIsNone(role_of(target(256,False)))
        self.assertIsNone(role_of(target(258)))
        self.assertEqual(role_of(target(257)),'iphone')
    def test_position_when_laptop_only(self):
        f=FakeCCD(); self.assertEqual(placement([-5000,0,856,1852],[f.physical]),(0,1080))
    def test_compact_preserves_source_indices(self):
        f=FakeCCD(); paths,modes=f.paths(); keep,m=a.compact_ccd([paths[0],paths[2]],modes)
        self.assertEqual(len(m),2);self.assertEqual(keep[1].source.mode,1);self.assertEqual(struct.unpack_from('<II',m[1],16),(856,1852))
    def test_refuses_wrong_resolution(self):
        f=FakeCCD(); f.ds[1]['width']=3840
        with tempfile.TemporaryDirectory() as temp, patch.object(a,'api',return_value=None),patch.object(a,'active_displays',side_effect=lambda:f.ds),patch.object(a,'raw_ccd',side_effect=lambda u,flags=2:f.paths(flags)),patch.object(a,'ccd_targets',side_effect=f.get_targets),patch.object(a,'apply_ccd',side_effect=f.apply):
            c=Controller(Path(temp)/'profiles.json')
            with self.assertRaises(RuntimeError):c.prepare()
            self.assertEqual(f.calls,[])
class FakeController:
    def __init__(self):self.g={};self.actions=[]
    def prepare(self):self.g={}
    def geometry(self):return dict(self.g)
    def on(self,r):
        _,w,h=ROLES[r];m=dict(left=0,top=0,width=w,height=h);self.g[r]=m;self.actions.append(('on',r));return m
    def off(self,r):self.g.pop(r,None);self.actions.append(('off',r))
class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.c=FakeController(); caps={r:Capture(True,(w,h),dict(left=0,top=0,width=w,height=h)) for r,(_,w,h) in ROLES.items()}
        self.m=MultiManager(self.c,caps,False,DisplaySession);self.m.start()
        self.s=ThreadingHTTPServer(('127.0.0.1',0),make_handler(self.m.channels,'test'));self.s.daemon_threads=True
        threading.Thread(target=self.s.serve_forever,daemon=True).start()
    def tearDown(self):self.s.shutdown();self.s.server_close();self.m.close()
    def get(self,path):
        c=http.client.HTTPConnection('127.0.0.1',self.s.server_port,timeout=8)
        try:c.request('GET',path);r=c.getresponse();return r.status,dict(r.getheaders()),r.read()
        finally:c.close()
    def test_lifecycle(self):
        self.assertEqual(self.get('/bad/iphone/info')[0],404); self.assertEqual(self.get('/test/iphone/')[0],200); self.assertEqual(self.c.g,{})
        self.assertEqual(json.loads(self.get('/test/info')[2])['width'],1024)
        self.assertEqual(json.loads(self.get('/test/iphone/info')[2])['width'],856)
        p='/test/iphone/delta.jpg?c=abcd1234&a=0&q=65&s=100&f=60';status,h,b=self.get(p);self.assertEqual(status,200);self.assertEqual(h['X-Size'],'856,1852');self.assertTrue(b.startswith(b'\xff\xd8'))
        status,h,b=self.get('/test/ipad/delta.jpg?c=abcd1234&a=0&s=100&f=60');self.assertEqual(h['X-Size'],'1024,768')
        with self.m.lock:self.m.last['ipad']=time.monotonic()-16;self.m.tick()
        self.assertEqual(set(self.c.g),{'iphone'}); self.assertEqual(self.get('/test/ipad/info')[0],200);self.assertEqual(set(self.c.g),{'iphone','ipad'})
        with self.m.lock:self.m.last['iphone']=time.monotonic()-16;self.m.tick()
        self.assertEqual(set(self.c.g),{'ipad'})
    def test_no_cross_route(self):
        self.assertEqual(self.get('/test/unknown/info')[0],404);self.assertEqual(self.get('/test/iphone/heartbeat')[0],200);self.assertEqual(self.c.g,{})
        self.assertEqual(self.get('/test/iphone')[0],302)
if __name__=='__main__':unittest.main()
