"""Independent viewer lifetimes; serialize all Windows topology operations."""
import threading,time

class Channel:
    def __init__(self, parent, role): self.parent=parent; self.role=role
    def acquire(self): return self.parent.acquire(self.role)
    def current(self): return self.parent.current(self.role)
    def heartbeat(self): self.parent.heartbeat(self.role)
    def mouse_event(self,session,*args): return self.parent.mouse_event(self.role,session,*args)

class MultiManager:
    def __init__(self,controller,captures,touch,session_factory,timeout=15):
        self.controller=controller; self.captures=captures; self.touch=touch; self.factory=session_factory; self.timeout=timeout
        self.lock=threading.RLock(); self.sessions={}; self.last={}; self.errors={}; self.retry={}; self.stop=threading.Event(); self.closed=False; self.owner=None; self.worker=None; self.pending=set(); self.next_off={}
        self.channels={r:Channel(self,r) for r in captures}
    def start(self):
        self.controller.prepare(); self.worker=threading.Thread(target=self.watch,daemon=True); self.worker.start()
    def drop(self,r):
        s=self.sessions.pop(r,None)
        if s: s.close()
        if self.owner==r: self.owner=None
    def refresh(self):
        g=self.controller.geometry()
        for r,s in list(self.sessions.items()):
            if g.get(r)!=s.monitor:
                self.drop(r)
                print(r+' layout changed; capture reset',flush=True)
        return g
    def off(self,r):
        self.drop(r)
        try:
            self.controller.off(r); self.pending.discard(r); self.next_off.pop(r,None)
            print(r+' virtual monitor OFF',flush=True)
        except Exception as e:
            self.pending.add(r); self.next_off[r]=time.monotonic()+5
            print(r+' OFF failed (will retry):',e,flush=True)
        try: self.refresh()
        except Exception as e: print('Display refresh:',e,flush=True)
    def acquire(self,r):
        with self.lock:
            if self.closed: raise RuntimeError('Server stopping')
            now=time.monotonic(); self.last[r]=now; self.pending.discard(r)
            if r in self.sessions: return self.sessions[r]
            if now<self.retry.get(r,0): raise RuntimeError(self.errors[r])
            try:
                monitor=self.controller.on(r)
                self.refresh()
                cap=self.captures[r]; index=next((i for i,m in enumerate(cap.list_monitors(),1) if all(m.get(k)==v for k,v in monitor.items())),None)
                if index is None: raise RuntimeError('Virtual display not found by capture engine')
                self.sessions[r]=self.factory(cap,monitor,index,self.touch); self.last[r]=time.monotonic()
                print(r+' viewer connected: virtual monitor ON',flush=True)
                return self.sessions[r]
            except Exception as e:
                self.errors[r]=str(e); self.retry[r]=time.monotonic()+5
                self.off(r); raise
    def current(self,r):
        with self.lock: return self.sessions.get(r)
    def heartbeat(self,r):
        with self.lock:
            if r in self.sessions: self.last[r]=time.monotonic()
    def mouse_event(self,r,session,action,x,y):
        with self.lock:
            if self.sessions.get(r) is not session: return False
            if self.owner and self.owner!=r:
                if action not in ('tap','down'): return False
                old=self.sessions.get(self.owner)
                if old: old.mouse.event('cancel',0,0)
                self.owner=None
            if action=='down': self.owner=r
            session.mouse.event(action,x,y)
            if action in ('up','cancel','tap'): self.owner=None
            return True
    def tick(self):
        with self.lock:
            if self.closed: return
            try: g=self.refresh()
            except Exception as e:
                for r in list(self.sessions): self.drop(r)
                print('Display layout check:',e,flush=True); return
            now=time.monotonic()
            for r in self.channels:
                if r in g and now-self.last.get(r,0)>=self.timeout and now>=self.next_off.get(r,0): self.off(r)
                elif r in self.pending and now>=self.next_off.get(r,0) and now-self.last.get(r,0)>=self.timeout: self.off(r)
    def watch(self):
        while not self.stop.wait(1): self.tick()
    def close(self):
        self.stop.set()
        with self.lock:
            if self.closed: return
            self.closed=True
            for r in self.channels: self.drop(r)
            for r in self.channels: self.off(r)
