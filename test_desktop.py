import unittest,tempfile,socket,urllib.request
from pathlib import Path
from desktop_service import DesktopService,DEFAULTS,load_settings,save_settings,validate_settings
from test_v4 import FakeController
from multi_display import ROLES
from server import Capture

def available_port():
    with socket.socket() as s:s.bind(('127.0.0.1',0));return s.getsockname()[1]

def caps():return {r:Capture(True,(w,h),dict(left=0,top=0,width=w,height=h)) for r,(_,w,h) in ROLES.items()}
class DesktopTests(unittest.TestCase):
    def test_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            p=Path(temp)/'desktop_settings.json';self.assertEqual(load_settings(p),DEFAULTS)
            values=dict(port=8081,idle_seconds=20,touch=True);save_settings(values,p);self.assertEqual(load_settings(p),values)
            with self.assertRaises(ValueError):save_settings(dict(values,port=0),p)
            self.assertEqual(load_settings(p),values)
            p.write_text('bad');self.assertEqual(load_settings(p),DEFAULTS)
    def test_lifecycle(self):
        c=FakeController();service=DesktopService(lambda:c,caps,lambda:'test-token','127.0.0.1');values=dict(DEFAULTS,port=available_port())
        try:
            for _ in range(2):
                service.start(values);self.assertTrue(service.snapshot()['running']);port=service.server.server_port
                for role in ROLES:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/test-token/{role}/info',timeout=3) as response:self.assertEqual(response.status,200)
                self.assertEqual(set(c.geometry()),set(ROLES));self.assertEqual(service.snapshot()['roles'],dict(ipad='Connected',iphone='Connected'))
                service.stop();self.assertEqual(c.geometry(),{});self.assertFalse(service.snapshot()['running'])
        finally:service.stop()
    def test_port_conflict_does_not_change_displays(self):
        c=FakeController();c.g={'ipad':{'width':1024}}
        service=DesktopService(lambda:c,caps,lambda:'test-token','127.0.0.1')
        with socket.socket() as s:
            s.bind(('127.0.0.1',0));s.listen()
            with self.assertRaises(OSError):service.start(dict(DEFAULTS,port=s.getsockname()[1]))
            self.assertEqual(c.g,{'ipad':{'width':1024}});self.assertIsNone(service.server)
    def test_touch_opt_in(self):
        self.assertFalse(DEFAULTS['touch'])
        with self.assertRaises(ValueError):validate_settings(dict(DEFAULTS,touch='yes'))
if __name__=='__main__':unittest.main()
