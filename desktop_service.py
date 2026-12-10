"""Desktop UI adapter for the proven V4.1.1 server; no capture changes."""
import json, threading, os, time
from pathlib import Path
from server import (Capture, DisplaySession, ThreadingHTTPServer, make_handler,
                    persistent_token, get_addresses)
from multi_session import MultiManager

ROOT = Path(__file__).resolve().parent
SETTINGS = ROOT / 'desktop_settings.json'
DEFAULTS = {'port':8080, 'idle_seconds':15, 'touch':False}

def validate_settings(values):
    port, idle, touch = values['port'], values['idle_seconds'], values['touch']
    if type(port) is not int or not 1024 <= port <= 65535: raise ValueError('Port must be 1024–65535.')
    if type(idle) is not int or not 10 <= idle <= 300: raise ValueError('Idle timeout must be 10–300 seconds.')
    if type(touch) is not bool: raise ValueError('Invalid touch setting.')
    return dict(port=port, idle_seconds=idle, touch=touch)

def load_settings(path=SETTINGS):
    try: return validate_settings({**DEFAULTS, **json.loads(path.read_text(encoding='utf-8'))})
    except (OSError, ValueError, TypeError, KeyError): return DEFAULTS.copy()

def save_settings(values, path=SETTINGS):
    values=validate_settings(values)
    temp=path.with_suffix('.tmp'); temp.write_text(json.dumps(values,indent=2),encoding='utf-8'); os.replace(temp,path)
    return values

class DesktopService:
    def __init__(self, controller_factory=None, capture_factory=None, token_factory=persistent_token, bind='0.0.0.0'):
        self.controller_factory=controller_factory; self.capture_factory=capture_factory; self.token_factory=token_factory; self.bind=bind
        self.manager=None; self.server=None; self.thread=None; self.token=None; self.lock=threading.RLock(); self.addresses=[]; self.address_time=0; self.address_lock=threading.Lock()
    def start(self, values):
        values=validate_settings(values)
        with self.lock:
            if self.server is not None: return
            token=self.token_factory()
            if self.controller_factory is None:
                from multi_display import Controller
                controller=Controller()
            else: controller=self.controller_factory()
            caps=(self.capture_factory or (lambda: {'ipad':Capture(False,(1024,768)), 'iphone':Capture(False,(856,1852))}))()
            manager=MultiManager(controller,caps,values['touch'],DisplaySession,values['idle_seconds'])
            # Bind before changing display topology. An old server must not be disturbed.
            http=ThreadingHTTPServer((self.bind,values['port']),make_handler(manager.channels,token)); http.daemon_threads=True
            try: manager.start()
            except BaseException:
                http.server_close()
                # Do not detach anything if initial profile validation failed.
                raise
            self.manager,self.server,self.token=manager,http,token
            self.thread=threading.Thread(target=http.serve_forever,name='display-http',daemon=True); self.thread.start()
    def stop(self):
        with self.lock:
            if self.server is None:return
            http, manager, thread=self.server,self.manager,self.thread
            try:
                http.shutdown(); http.server_close(); thread.join(timeout=3); manager.close()
            finally: self.server=self.manager=self.thread=self.token=None
            # MultiManager retries during normal use, but shutdown cannot retry forever.
            if manager.pending: raise RuntimeError('Could not detach '+', '.join(sorted(manager.pending))+'. Use Windows Display settings.')
    def snapshot(self):
        # UI calls must never block behind a Windows CCD operation.
        if not self.lock.acquire(blocking=False): return None
        try:
            if self.server is None:return {'running':False,'roles':{},'urls':{}}
            manager=self.manager
            if not manager.lock.acquire(blocking=False): return None
            try:
                roles={r:('Connected' if r in manager.sessions else 'Detach retry' if r in manager.pending else 'Waiting') for r in manager.channels}
            finally:manager.lock.release()
            if time.monotonic()-self.address_time>5 and self.address_lock.acquire(blocking=False):
                self.address_time=time.monotonic()
                def update_addresses():
                    try:self.addresses=get_addresses()
                    finally:self.address_lock.release()
                threading.Thread(target=update_addresses,daemon=True).start()
            return {'running':True,'roles':roles,'urls':{r:[f'http://{ip}:{self.server.server_port}/{self.token}/{r}/' for ip in self.addresses] for r in roles}}
        finally:self.lock.release()
