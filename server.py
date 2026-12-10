"""Legacy Display v3 - private LAN delta viewer for Windows / old Safari."""
import argparse, ctypes, io, json, math, secrets, socket, sys, threading, time, contextlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer as BaseThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from PIL import Image, ImageDraw, ImageChops

class ThreadingHTTPServer(BaseThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # Safari may close an idle keep-alive socket while the server reads.
        if isinstance(sys.exc_info()[1], (ConnectionResetError, BrokenPipeError, ConnectionAbortedError, TimeoutError)):
            return
        super().handle_error(request, client_address)

from app_paths import RESOURCE_DIR as ROOT, DATA_DIR
TOKEN_FILE = DATA_DIR / 'access_token.txt'

def persistent_token():
    # Keep the private URL stable across restarts; do not ship a shared token.
    try:
        token = TOKEN_FILE.read_text(encoding='ascii').strip()
    except FileNotFoundError:
        token = secrets.token_urlsafe(18)
        try:
            with TOKEN_FILE.open('x', encoding='ascii') as f:
                f.write(token + '\n')
        except FileExistsError:
            token = TOKEN_FILE.read_text(encoding='ascii').strip()
    except (OSError, UnicodeError) as e:
        raise SystemExit(f'Cannot read {TOKEN_FILE}: {e}')
    if len(token) != 24 or any(c not in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_' for c in token):
        raise SystemExit('Invalid access_token.txt. Delete it to generate a new private URL.')
    return token

def dpi_setup():
    if sys.platform == 'win32':
        try:
            if ctypes.windll.shcore.SetProcessDpiAwareness(2) == 0: return
        except Exception: pass
        try: ctypes.windll.user32.SetProcessDPIAware()
        except Exception: pass

def get_addresses():
    ips = set()
    try:
        ips.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError: pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(('192.0.2.1', 9)); ips.add(s.getsockname()[0])
    except OSError: pass
    return sorted(i for i in ips if not i.startswith(('127.','169.254.')) and i != '0.0.0.0')

class Capture:
    def __init__(self, demo, limit=(1024,768), demo_monitor=None):
        self.demo = demo; self.limit=limit; self.demo_monitor=demo_monitor or dict(left=0,top=0,width=1024,height=768)
        self.lock = threading.Lock()
        self.local = threading.local()
        self.monitors = self.list_monitors()
    def list_monitors(self):
        if self.demo: return [dict(self.demo_monitor)]
        import mss
        with getattr(mss, "MSS", mss.mss)() as s: return [dict(m) for m in s.monitors[1:]]
    def raw(self, monitor, quality, scale, grabber=None):
        with self.lock:
            if self.demo:
                im = Image.new('RGB',(monitor['width'],monitor['height']),'#151c30'); d=ImageDraw.Draw(im)
                d.rectangle((0,0,1024,64),fill='#263653'); d.text((28,24),'LEGACY DISPLAY / TEST SIGNAL',fill='white')
                for n in range(8): d.rectangle((40+n*118,110,120+n*118,170),fill=['#d26b62','#e2ad58','#a5c879','#70c7bd','#649bd1','#8e7dd1','#d28ec2','#eeeeee'][n])
                x=int(time.monotonic()*150)%850; d.ellipse((x,300,x+100,400),fill='#73d6be'); d.text((40,500),time.strftime('%H:%M:%S'),fill='white')
            else:
                shot=grabber.grab(monitor)
                im=Image.frombytes("RGB",shot.size,shot.bgra,"raw","BGRX")
                if sys.platform == 'win32':
                    from ctypes.wintypes import POINT
                    p=POINT()
                    if ctypes.windll.user32.GetCursorPos(ctypes.byref(p)):
                        x,y=p.x-monitor['left'],p.y-monitor['top']
                        if 0<=x<im.width and 0<=y<im.height:
                            d=ImageDraw.Draw(im); pts=[(x,y),(x,y+20),(x+5,y+15),(x+10,y+24),(x+14,y+22),(x+9,y+13),(x+16,y+13)]
                            d.polygon(pts,fill='white',outline='black')
            factor=min(self.limit[0]/im.width,self.limit[1]/im.height,1)*scale/100
            if factor<1: im=im.resize((max(1,round(im.width*factor)),max(1,round(im.height*factor))),Image.Resampling.BILINEAR)
            return im

class LatestCapture:
    """One producer, one latest RGB image. No frame queue; capture sleeps when idle."""
    def __init__(self, cap, monitor):
        self.cap=cap; self.monitor=monitor; self.cv=threading.Condition()
        self.profile=None; self.latest=None; self.seq=0; self.stream_epoch=0; self.until=0; self.closed=False; self.error=None
        self.worker=threading.Thread(target=self.run,daemon=True); self.worker.start()
    def run(self):
        grabber=None
        try:
            while True:
                with self.cv:
                    while not self.closed and (self.profile is None or time.monotonic()>self.until):
                        self.cv.wait(1)
                    if self.closed: return
                    profile=self.profile
                begin=time.monotonic()
                try:
                    if not self.cap.demo and grabber is None:
                        import mss
                        grabber=getattr(mss,'MSS',mss.mss)()
                    q,scale,fps=profile
                    data=self.cap.raw(self.monitor,q,scale,grabber)
                    with self.cv:
                        if self.profile==profile:
                            self.seq+=1; self.latest=(profile,self.seq,begin,data,round((time.monotonic()-begin)*1000)); self.error=None; self.cv.notify_all()
                except Exception as exc:
                    if grabber is not None:
                        try: grabber.close()
                        except Exception: pass
                        grabber=None
                    with self.cv:
                        self.error=str(exc); self.cv.notify_all()
                    time.sleep(.3)
                    continue
                with self.cv:
                    delay=max(0,1/fps-(time.monotonic()-begin))
                    if self.profile==profile and not self.closed: self.cv.wait(delay)
        finally:
            if grabber is not None: grabber.close()
    def get(self,profile,after=0):
        deadline=time.monotonic()+4
        with self.cv:
            self.until=time.monotonic()+3
            if self.profile!=profile:
                self.profile=profile; self.latest=None; self.error=None; self.cv.notify_all()
            elif self.latest is None or time.monotonic()-self.latest[2]>2:
                self.cv.notify_all()
            while not self.closed:
                f=self.latest
                if f and f[0]==profile and f[1]>after and time.monotonic()-f[2]<max(.25,2/profile[2]): return f
                remaining=deadline-time.monotonic()
                if remaining<=0: raise RuntimeError(self.error or 'Capture timeout')
                self.cv.wait(remaining)
            raise RuntimeError('Capture stopped')
    def stream_switch(self):
        with self.cv:
            self.stream_epoch+=1
            return self.stream_epoch
    def close(self):
        with self.cv: self.closed=True; self.cv.notify_all()
        self.worker.join(2)

def jpeg(im, quality):
    b=io.BytesIO()
    im.save(b,'JPEG',quality=quality,subsampling=0 if quality>=75 else 2)
    return b.getvalue()

class DeltaEngine:
    """Per viewer acknowledged baseline. No backlog. Full frame after lost ACK.
    A single aligned dirty rectangle keeps decoding/draw overhead small on iOS 9.
    """
    def __init__(self):
        self.lock=threading.Lock(); self.clients={}
    def update(self, client, ack, profile, frame, sharp):
        _, seq, stamp, im, capture_ms=frame
        q,scale,fps=profile; now=time.monotonic(); w,h=im.size
        with self.lock:
            for key,state in list(self.clients.items()):
                if now-state['seen']>45: del self.clients[key]
            state=self.clients.get(client)
            if state is None and len(self.clients)>=8:
                del self.clients[min(self.clients,key=lambda k:self.clients[k]['seen'])]
            full=not state or state['id']!=ack or state['profile']!=profile or state['im'].size!=im.size or state['sharp']!=sharp
            rect=(0,0,w,h); mode='full'; quality=q
            if not full:
                state['seen']=now
                diff=ImageChops.difference(im,state['im']); bbox=diff.getbbox()
                if bbox is None:
                    if sharp and q<80 and not state['refined'] and now-state['changed']>.75:
                        quality=82; mode='refine'
                    else:
                        return b'',{'X-Kind':'idle','X-Frame-Seq':ack,'X-Capture-Ms':capture_ms}
                else:
                    x0,y0,x1,y1=bbox
                    # Align to JPEG MCU boundaries to limit boundary artifacts.
                    rect=(x0//16*16,y0//16*16,min(w,(x1+15)//16*16),min(h,(y1+15)//16*16))
                    area=(rect[2]-rect[0])*(rect[3]-rect[1])
                    if area<w*h*.62 and now-state['keytime']<12:
                        mode='patch'
                    else:
                        rect=(0,0,w,h)
            data=jpeg(im.crop(rect) if mode=='patch' else im,quality)
            x,y,r,b=rect
            self.clients[client]={'id':seq,'im':im,'profile':profile,'seen':now,'changed':state['changed'] if mode=='refine' else now,'keytime':state['keytime'] if mode=='patch' else now,'refined':mode=='refine','sharp':sharp}
            return data,{'X-Kind':mode,'X-Frame-Seq':seq,'X-Rect':f'{x},{y},{r-x},{b-y}','X-Size':f'{w},{h}','X-Capture-Ms':capture_ms,'X-Frame-Age':round((now-stamp)*1000)}

class Mouse:
    def __init__(self, enabled, monitor):
        self.enabled=enabled; self.monitor=monitor; self.lock=threading.Lock(); self.down=False; self.last=0; self.closed=False
        if enabled: threading.Thread(target=self.watchdog,daemon=True).start()
    def release(self):
        if self.down:
            ctypes.windll.user32.mouse_event(4,0,0,0,0); self.down=False
    def watchdog(self):
        while not self.closed:
            time.sleep(.2)
            with self.lock:
                if self.down and time.monotonic()-self.last>2.5: self.release()
    def close(self):
        with self.lock:
            self.closed=True; self.release()
    def event(self, action, x, y):
        with self.lock:
            if self.closed: return
            self.last=time.monotonic(); m=self.monitor
            if action=='cancel': self.release(); return
            ctypes.windll.user32.SetCursorPos(m['left']+round(x*(m['width']-1)),m['top']+round(y*(m['height']-1)))
            if action=='down' and not self.down:
                ctypes.windll.user32.mouse_event(2,0,0,0,0); self.down=True
            elif action=='up': self.release()
            elif action=='tap':
                self.release(); ctypes.windll.user32.mouse_event(2,0,0,0,0); ctypes.windll.user32.mouse_event(4,0,0,0,0)

class DisplaySession:
    def __init__(self, cap, monitor, index, touch):
        self.cap=cap; self.monitor=monitor; self.index=index
        self.mouse=Mouse(touch,monitor); self.broker=LatestCapture(cap,monitor)
        self.delta=DeltaEngine()
    def close(self):
        self.mouse.close(); self.broker.close()

class AutoManager:
    def __init__(self, cap, touch, timeout=15, controller=None):
        if controller is None:
            import auto_display as controller
        self.controller=controller; self.cap=cap; self.touch=touch; self.timeout=timeout
        self.lock=threading.RLock(); self.session=None; self.last=0; self.closed=False
        self.next_attempt=0; self.last_error=''; self.stop=threading.Event(); self.last_check=0
    def start(self):
        # Detach only VDD, keeping physical screens active.
        self.controller.deactivate()
        self.worker=threading.Thread(target=self.watch,daemon=True); self.worker.start()
    def acquire(self):
        with self.lock:
            if self.closed: raise RuntimeError('Server stopping')
            self.last=time.monotonic()
            if self.session is not None: return self.session
            if self.last < self.next_attempt: raise RuntimeError(self.last_error)
            try:
                monitor=self.controller.activate()
                monitors=self.cap.list_monitors()
                index=next((i for i,m in enumerate(monitors,1) if all(m.get(k)==v for k,v in monitor.items())),None)
                if index is None: raise RuntimeError('Virtual display not found by capture engine')
                self.session=DisplaySession(self.cap,monitor,index,self.touch)
                self.last=time.monotonic()
                print('iPad viewer connected: virtual monitor ON',flush=True)
                return self.session
            except Exception as e:
                try: self.controller.deactivate()
                except Exception as cleanup: print('Activation cleanup:',cleanup,flush=True)
                self.next_attempt=time.monotonic()+5; self.last_error=str(e)
                raise
    def current(self):
        with self.lock: return self.session
    def heartbeat(self):
        # Only a viewer that is actually streaming can keep a session alive.
        with self.lock:
            if self.session is not None: self.last=time.monotonic()
    def expire(self):
        with self.lock:
            if self.session is not None and time.monotonic()-self.last>=self.timeout:
                self.session.close(); self.session=None
                try:
                    self.controller.deactivate()
                    print('iPad viewer idle/disconnected: virtual monitor OFF',flush=True)
                except Exception as e: print('Auto monitor OFF failed:',e,flush=True)
    def watch(self):
        while not self.stop.wait(.5):
            self.expire()
            if time.monotonic()-self.last_check>=2:
                with self.lock:
                    self.last_check=time.monotonic()
                    if self.session is not None and hasattr(self.controller,'layout'):
                        try:
                            _, virtual, safe=self.controller.layout()
                            if not safe or not virtual or any(virtual[0][k]!=v for k,v in self.session.monitor.items()):
                                self.session.close(); self.session=None
                                print('Display layout changed; capture stopped. Reconnecting if safe.',flush=True)
                                try: self.controller.deactivate()
                                except Exception as e: print('Layout cleanup:',e,flush=True)
                        except Exception as e:
                            self.session.close(); self.session=None
                            print('Display check failed:',e,flush=True)
    def close(self):
        self.stop.set()
        with self.lock:
            self.closed=True
            if self.session is not None: self.session.close(); self.session=None
            try: self.controller.deactivate()
            except Exception as e: print('Monitor cleanup:',e,flush=True)

class ManualManager:
    def __init__(self, cap, monitor, index, touch): self.session=DisplaySession(cap,monitor,index,touch)
    def acquire(self): return self.session
    def current(self): return self.session
    def heartbeat(self): pass
    def close(self): self.session.close()

def make_handler(managers, token):
    prefix='/'+token+'/'
    class Handler(BaseHTTPRequestHandler):
        protocol_version="HTTP/1.1"
        def setup(self):
            super().setup(); self.connection.settimeout(8); self.connection.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
        def log_message(self,*args): pass
        def send_data(self, code, mime, data, headers=None):
            self.send_response(code); self.send_header('Content-Type',mime)
            if code!=204: self.send_header('Content-Length',str(len(data)))
            self.send_header('Cache-Control','no-store, no-cache, must-revalidate, max-age=0'); self.send_header('Pragma','no-cache')
            self.send_header('X-Content-Type-Options','nosniff'); self.send_header('X-Frame-Options','DENY'); self.send_header('Referrer-Policy','no-referrer');
            for key,value in (headers or {}).items(): self.send_header(key,str(value))
            self.end_headers()
            self.wfile.write(data)
        def js(self,code,obj): self.send_data(code,'application/json',json.dumps(obj).encode())
        def route(self,path):
            if not path.startswith(prefix): return None,None,None
            rest=path[len(prefix):]; role='ipad'
            if '/' in rest:
                role,rest=rest.split('/',1)
            if role not in managers: return None,None,None
            return role,rest,managers[role]
        def do_GET(self):
            u=urlsplit(self.path)
            try:
                if u.path in (prefix+'ipad',prefix+'iphone'):
                    self.send_response(302); self.send_header('Location',u.path+'/'); self.send_header('Content-Length','0'); self.end_headers(); return
                role,path,manager=self.route(u.path)
                if manager is None: return self.js(404,{'error':'Open the private URL printed on the PC.'})
                if path=='': return self.send_data(200,'text/html; charset=utf-8',(ROOT/('iphone.html' if role=='iphone' else 'viewer.html')).read_bytes())
                if path=='info':
                    session=manager.acquire(); monitor=session.monitor
                    return self.js(200,{'monitor':session.index,'width':monitor['width'],'height':monitor['height'],'touch':session.mouse.enabled,'demo':session.cap.demo})
                if path=='heartbeat':
                    manager.heartbeat(); return self.js(200,{'ok':True})
                if path in ('frame.jpg','stream.mjpg','delta.jpg'):
                    session=manager.acquire(); broker=session.broker; delta=session.delta
                    q=parse_qs(u.query); quality=max(25,min(90,int(q.get('q',['45'])[0]))); scale=max(35,min(100,int(q.get('s',['75'])[0]))); fps=max(5,min(60 if role=='iphone' else 30,int(q.get('f',['15'])[0])))
                    profile=(quality,scale,fps)
                    if path=='delta.jpg':
                        client=q.get('c',[''])[0]; ack=int(q.get('a',['0'])[0]); sharp=q.get('sharp',['0'])[0]=='1'
                        if not 8<=len(client)<=64 or not client.isalnum(): return self.js(400,{'error':'Invalid viewer ID'})
                        broker.stream_switch()
                        frame=broker.get(profile)
                        data,headers=delta.update(client,ack,profile,frame,sharp)
                        return self.send_data(200 if data else 204,'image/jpeg',data,headers)
                    if path=='frame.jpg':
                        broker.stream_switch()
                        _,seq,stamp,im,ms=broker.get(profile)
                        return self.send_data(200,'image/jpeg',jpeg(im,quality),{'X-Capture-Ms':ms,'X-Frame-Seq':seq})
                    # Close-delimited multipart stream; no chunked encoding needed for old Safari.
                    epoch=broker.stream_switch()
                    self.close_connection=True; self.connection.settimeout(2); self.connection.setsockopt(socket.SOL_SOCKET,socket.SO_SNDBUF,65536)
                    self.send_response(200); self.send_header('Content-Type','multipart/x-mixed-replace; boundary=legacyframe'); self.send_header('Cache-Control','no-store'); self.send_header('Connection','close'); self.end_headers()
                    seq=0
                    try:
                        while not broker.closed and broker.stream_epoch==epoch:
                            _,seq,stamp,im,ms=broker.get(profile,seq)
                            data=jpeg(im,quality)
                            if broker.stream_epoch!=epoch: break
                            part=b'--legacyframe\r\nContent-Type: image/jpeg\r\nContent-Length: '+str(len(data)).encode()+b'\r\n\r\n'+data+b'\r\n'
                            self.wfile.write(part); self.wfile.flush()
                            if manager.current() is session: manager.heartbeat()
                    except (OSError,RuntimeError): return
                if path=='ping': return self.js(200,{'ok':True})
                return self.js(404,{'error':'Not found'})
            except (BrokenPipeError, ConnectionResetError, TimeoutError): pass
            except Exception as e:
                print('Capture/HTTP error:',e,flush=True)
                try: self.js(503,{'error':'Capture failed; check the PC console.'})
                except OSError: pass
        def do_POST(self):
            try:
                role,path,manager=self.route(self.path)
                if manager is None or path!='mouse': return self.js(403,{'error':'Invalid URL'})
                session=manager.current()
                if session is None: return self.js(409,{'error':'Display not active'})
                mouse=session.mouse
                if not mouse.enabled: return self.js(403,{'error':'Touch disabled'})
                if self.headers.get('Content-Type','').split(';')[0]!='application/json': return self.js(415,{'error':'JSON only'})
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=512: return self.js(400,{'error':'Invalid body'})
                obj=json.loads(self.rfile.read(n)); a=obj['a']; x=float(obj['x']); y=float(obj['y'])
                if a not in ('tap','down','move','up','cancel') or not all(math.isfinite(v) and 0<=v<=1 for v in (x,y)): return self.js(400,{'error':'Invalid input'})
                if hasattr(manager,'mouse_event'):
                    if not manager.mouse_event(session,a,x,y): return self.js(409,{'error':'Mouse busy or display changed'})
                else: mouse.event(a,x,y)
                self.js(200,{'ok':True})
            except (BrokenPipeError,ConnectionResetError,TimeoutError): pass
            except Exception:
                try: self.js(400,{'error':'Invalid input'})
                except OSError: pass
    return Handler

def main():
    from multi_session import MultiManager
    p=argparse.ArgumentParser(); p.add_argument('--auto',action='store_true'); p.add_argument('--idle-seconds',type=int,default=15); p.add_argument('--demo',action='store_true'); p.add_argument('--monitor',type=int); p.add_argument('--port',type=int,default=8080); p.add_argument('--touch',action='store_true'); p.add_argument('--bind',default='0.0.0.0'); args=p.parse_args()
    dpi_setup(); print('\nLEGACY DISPLAY / V1.0 DESKTOP EDITION / STABLE URL\n')
    touch=args.touch and not args.demo and sys.platform=='win32'; token=persistent_token()
    if args.auto:
        if args.demo or sys.platform!='win32': raise SystemExit('Auto monitor requires Windows.')
        from multi_display import Controller
        caps={'ipad':Capture(False,(1024,768)), 'iphone':Capture(False,(856,1852))}
        manager=MultiManager(Controller(),caps,touch,DisplaySession,max(10,args.idle_seconds)); managers=manager.channels
    else:
        cap=Capture(args.demo); roles={}
        for i,m in enumerate(cap.monitors,1): print(f"  [{i}] {m['width']} x {m['height']} | position {m['left']}, {m['top']}")
        index=args.monitor or int(input('Choose manual capture display: '))
        if not 1<=index<=len(cap.monitors): raise SystemExit('Invalid display number')
        manager=ManualManager(cap,cap.monitors[index-1],index,touch); managers={'ipad':manager}
    server=ThreadingHTTPServer((args.bind,args.port),make_handler(managers,token)); server.daemon_threads=True
    if args.auto:
        try: manager.start()
        except Exception as e:
            server.server_close(); raise SystemExit('Auto monitor setup failed: '+str(e)+'\nEnable both virtual displays with correct resolution in Windows, then retry. No global topology switch.')
    print('Auto monitor independent timeout:',args.idle_seconds,'seconds' if args.auto else '(manual)')
    for ip in (get_addresses() if args.bind=='0.0.0.0' else [args.bind]):
        for role in managers: print(f'  {role}: http://{ip}:{server.server_port}/{token}/{role}/')
    print(f'  Old iPad bookmark: http://127.0.0.1:{server.server_port}/{token}/ (same path on LAN)')
    print('Touch:', 'ON' if touch else 'OFF','| Ctrl+C to stop cleanly. Keep private URL secret.',flush=True)
    console_handler=None
    if args.auto:
        try:
            @ctypes.WINFUNCTYPE(ctypes.c_int,ctypes.c_uint)
            def console_handler(event):
                if event in (2,5,6): manager.close(); return 1
                return 0
            ctypes.windll.kernel32.SetConsoleCtrlHandler(console_handler,1)
        except Exception: pass
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close(); manager.close()

if __name__=='__main__': main()
